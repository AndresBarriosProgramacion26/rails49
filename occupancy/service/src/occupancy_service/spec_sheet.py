"""spec-sheet: write a setup's spec sheet, as a client of the running service, from a computer
whose screen faces the camera."""

import argparse
import dataclasses
import json
import math
import random
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import date, datetime
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from occupancy_service.flip import Area

_FLIPS = 11  # The first is answered with one level only, and dropped.
_INTERVAL_S = (0.5, 1.5)
_ROUND_TRIPS = 10
_WINDOW_S = 60  # Read once a second.
_TIMEOUT_S = 10
_NOT_STORED = 409  # The service's answer to a camera delay measured on a stream.
_OUT = Path("../docs/hardware")


class Screen(Protocol):
    """A screen the camera sees, all black or all white."""

    def show(self, white: bool) -> bool:
        """Show white, or black. False once the person has asked to stop."""
        ...

    def close(self) -> None: ...


class TkScreen:
    """A borderless, topmost tkinter window the size of the screen. Esc, Ctrl-C in the window,
    or closing it asks to stop."""

    def __init__(self) -> None:
        import tkinter

        self._stopped = False
        self._root = tkinter.Tk()
        self._root.overrideredirect(True)
        width, height = self._root.winfo_screenwidth(), self._root.winfo_screenheight()
        self._root.geometry(f"{width}x{height}+0+0")
        self._root.attributes("-topmost", True)
        self._root.config(cursor="none")
        self._root.protocol("WM_DELETE_WINDOW", self._stop)
        self._root.bind("<Escape>", self._stop)
        self._root.bind("<Control-c>", self._stop)
        self._root.focus_force()
        self._root.update()

    def show(self, white: bool) -> bool:
        self._root.config(background="white" if white else "black")
        self._root.update()
        return not self._stopped

    def _stop(self, *_: object) -> None:
        self._stopped = True

    def close(self) -> None:
        self._root.destroy()


def write_sheet(
    base_url: str,
    screen_name: str,
    firmware: str | None,
    out: Path,
    screen: Screen,
    wait: Callable[[float], None] = time.sleep,
    flips: int = _FLIPS,
    window: int = _WINDOW_S,
    area: Area | None = None,
) -> Path:
    """Flip ``screen`` up to ``flips`` times to measure the camera's delay, close it, and finish
    the sheet from the answers as ``finish_sheet`` does, reading for ``window`` seconds. Each
    flip asks the service to read ``area`` of the frame, or with None the middle quarter. Each
    answer is appended to a samples file in ``out`` as it arrives. The person ends the flipping
    early through ``screen``, or with Ctrl-C. Returns the sheet's path."""
    out.mkdir(parents=True, exist_ok=True)
    samples = out / f"flips-{datetime.now():%Y%m%d-%H%M%S}.txt"
    print(f"spec-sheet: each flip's answer goes to {samples}", file=sys.stderr)
    try:
        answers = _flips(base_url.rstrip("/"), screen, wait, flips, samples, area)
    finally:
        screen.close()
    return finish_sheet(base_url, screen_name, firmware, out, answers, wait, window)


def finish_sheet(
    base_url: str,
    screen_name: str | None,
    firmware: str | None,
    out: Path,
    answers: list[float | None] | None,
    wait: Callable[[float], None] = time.sleep,
    window: int = _WINDOW_S,
) -> Path:
    """Store the camera's delays from ``answers``, the service's answer to each flip, on the
    service; read the running service for ``window`` seconds; and write the sheet to ``out``.
    Returns the sheet's path. The first answer is dropped, and a ``null`` left out. With no delay
    left, none is stored. A service stores no delay for a stream, and the sheet is written all
    the same. With ``answers`` None, no screen flipped: the sheet says the camera delay was not
    measured, and gives no report delay."""
    base = base_url.rstrip("/")
    samples = None if answers is None else [ms for ms in answers[1:] if ms is not None]
    if samples:
        body = json.dumps({"samples_ms": samples, "screen": screen_name}).encode()
        try:
            _send("PUT", f"{base}/camera-delay", body)
        except urllib.error.HTTPError as refused:
            if refused.code != _NOT_STORED:
                raise
    elif samples is not None:
        print("spec-sheet: no delay was measured, so none is stored", file=sys.stderr)
    round_trips = [_round_trip(f"{base}/setup") for _ in range(_ROUND_TRIPS)]
    readings = []
    for _ in range(window):
        readings.append(_latest(base))
        wait(1)
    bench = json.loads(_send("GET", f"{base}/setup")).get("bench")
    latest = readings[-1]
    rates = [r["camera"]["rate_fps"] for r in readings if "rate_fps" in r.get("camera", {})]
    rate = float(np.mean(rates)) if rates else None
    sheet = "\n".join(
        [
            *_title(latest, rate),
            *_setup(latest, firmware, rate),
            *_camera_delay(
                samples,
                0 if answers is None else max(0, len(answers) - 1),
                screen_name,
                round_trips,
            ),
            *_bench(bench, rate),
            *_running(readings, samples),
        ]
    )
    out.mkdir(parents=True, exist_ok=True)
    path = out / _name(latest)
    path.write_text(sheet)
    return path


def _flips(
    base: str,
    screen: Screen,
    wait: Callable[[float], None],
    flips: int,
    path: Path,
    area: Area | None,
) -> list[float | None]:
    """The service's answer to each of up to ``flips`` flips of ``area``, each written to ``path``
    as a line of JSON as it arrives. Ends early when the person asks ``screen`` to stop, or on
    Ctrl-C."""
    body = b"" if area is None else json.dumps({"area": dataclasses.asdict(area)}).encode()
    answers: list[float | None] = []
    with path.open("w") as file:
        try:
            screen.show(False)
            wait(_INTERVAL_S[1])
            for flip in range(flips):
                started = time.monotonic()
                if not screen.show(flip % 2 == 0):
                    break
                answers.append(json.loads(_send("POST", f"{base}/flip", body))["delay_ms"])
                file.write(f"{json.dumps(answers[-1])}\n")
                file.flush()
                wait(max(0.0, random.uniform(*_INTERVAL_S) - (time.monotonic() - started)))
        except KeyboardInterrupt:
            pass
    return answers


def _read_samples(path: Path) -> list[float | None]:
    """The answers in a samples file that ``write_sheet`` wrote."""
    return [json.loads(line) for line in path.read_text().splitlines()]


def _send(method: str, url: str, data: bytes | None = None) -> bytes:
    request = urllib.request.Request(url, data, method=method)
    with urllib.request.urlopen(request, timeout=_TIMEOUT_S) as response:
        return response.read()


def _round_trip(url: str) -> float:
    started = time.monotonic()
    _send("GET", url)
    return (time.monotonic() - started) * 1000


def _latest(base: str) -> dict[str, Any]:
    """The JSON part of ``latest``, with the service delay of each frame in its window."""
    request = urllib.request.Request(f"{base}/latest?times=1")
    with urllib.request.urlopen(request, timeout=_TIMEOUT_S) as response:
        head = f"Content-Type: {response.headers['Content-Type']}\r\n\r\n".encode()
        message = message_from_bytes(head + response.read(), policy=default)
    assert isinstance(message, EmailMessage)
    for part in message.iter_parts():
        if part.get_param("name", header="content-disposition") == "json":
            return json.loads(part.get_content())
    raise ValueError("latest has no json part")


def _title(latest: dict[str, Any], rate: float | None) -> list[str]:
    camera = latest.get("camera", {})
    named = camera.get("model", "A stream")
    cpu = latest.get("processor", {}).get("cpu", "an unreported processor")
    return [
        f"# {named}, {_mode(camera, rate)}, {cpu}",
        "",
        f"Measured on {date.today().isoformat()}. Every spread is the 95th percentile less the"
        " 5th.",
        "",
    ]


def _setup(latest: dict[str, Any], firmware: str | None, rate: float | None) -> list[str]:
    camera = latest.get("camera", {})
    processor = latest.get("processor", {})
    classifier = latest.get("classifier")
    detector = latest.get("detector")
    asked = camera.get("mode_asked")
    got = camera.get("mode_got")
    rows = [
        ("Camera", camera.get("model", "not reported")),
        ("USB id", camera.get("usb_id", "not reported")),
        ("Firmware", "not given" if firmware is None else f"{firmware} (as given)"),
        ("Mode asked", "none" if asked is None else _asked(asked)),
        ("Mode got", "not reported" if got is None else _got(got, rate)),
        ("CPU", processor.get("cpu", "not reported")),
        ("GPU", processor.get("gpu", "none")),
        (
            "Classifier",
            (
                "not loaded"
                if classifier is None
                else f"{classifier['engine']} on {classifier['device']}, version"
                f" {classifier['version']}"
            ),
        ),
        ("Detector", _detector(detector)),
    ]
    return [
        "## Setup",
        "",
        "| | |",
        "| :--- | :--- |",
        *(f"| {name} | {value} |" for name, value in rows),
        "",
    ]


def _camera_delay(
    samples: list[float] | None, flips: int, screen: str | None, round_trips: list[float]
) -> list[str]:
    """The camera delay over ``samples``, or, with None, that it was not measured."""
    table = []
    if samples:
        low, high = np.percentile(samples, [5, 95])
        table = [
            "| Flips | Mean | Spread | Longest |",
            "| ---: | ---: | ---: | ---: |",
            f"| {len(samples)} | {_ms(float(np.mean(samples)))} | {_ms(float(high - low))}"
            f" | {_ms(max(samples))} |",
            "",
        ]
    return [
        "## Camera delay",
        "",
        (
            "The camera delay was not measured."
            if samples is None
            else "From the screen flipping to the frame that shows it reaching the service. The"
            f" screen was {screen}, and the figure includes the screen's own delay."
            f" {len(samples)} of {flips} flips were seen."
        ),
        "",
        *table,
        f"A request's round trip to the service: mean {_ms(float(np.mean(round_trips)))},"
        f" longest {_ms(max(round_trips))}, over {len(round_trips)} requests.",
        "",
    ]


def _bench(bench: dict[str, Any] | None, rate: float | None) -> list[str]:
    if bench is None:
        return ["## Bench", "", "Not run.", ""]
    fixed, per_sensor = bench["fit"]["fixed_ms"], bench["fit"]["per_sensor_ms"]
    rows = [
        f"| {c['sensors_asked']} | {c['sensors_scored']} | {c['frames']} | {_ms(c['mean_ms'])}"
        f" | {_ms(c['p95_ms'] - c['p5_ms'])} | {_ms(c['longest_ms'])}"
        f" | {_ms(c['from_line_ms'])} |"
        for c in bench["counts"]
    ]
    if rate is None:
        limit = "The camera's frame rate was not reported, so where the prediction stops holding"
        limit += " is not known."
    elif per_sensor <= 0:
        limit = "The processing time does not grow with sensors in this fit."
    else:
        interval = 1000 / rate
        sensors = max(0, math.floor((interval - fixed) / per_sensor))
        limit = (
            f"It reaches the camera's frame interval, {_ms(interval)} at {rate:.1f} fps, at"
            f" {sensors} sensors. Past that the service falls behind the camera, and the"
            " prediction stops holding."
        )
    return [
        "## Bench",
        "",
        "The processing time per frame, against the sensors scored, on recorded frames.",
        "",
        "| Sensors asked | Sensors scored | Frames | Mean | Spread | Longest | From the line |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        *rows,
        "",
        f"The line: {_ms(fixed)} plus {per_sensor:.3f} ms per sensor. {limit}",
        "",
    ]


def _running(readings: list[dict[str, Any]], samples: list[float] | None) -> list[str]:
    """The running service over ``readings`` of ``latest``. A frame in two readings counts once.
    ``samples`` are the camera's delays, and a report delay is one of them plus one frame's
    service delay. With ``samples`` None, there is no report delay."""
    timings = [r.get("timings", {}) for r in readings]
    by_frame: dict[str, float] = {}
    for answer in readings:
        by_frame |= answer.get("times", {})
    service = np.array(list(by_frame.values()))

    def reading(name: str, field: str, unit: str) -> str:
        values = [t[field] for t in timings if field in t]
        if not values:
            return f"| {name} | not reported | | 0 | |"
        return f"| {name} | {round(float(np.mean(values)), 1):g}{unit} | | {len(values)} | |"

    def delay(name: str, values: np.ndarray) -> str:
        if not values.size:
            return f"| {name} | not reported | | 0 | |"
        low, high = np.percentile(values, [5, 95])
        return (
            f"| {name} | {_ms(float(values.mean()))} | {_ms(float(high - low))}"
            f" | {values.size} | {_ms(float(values.max()))} |"
        )

    report = [] if samples is None else [delay("Report delay", np.add.outer(service, samples))]
    return [
        "## Running service",
        "",
        f"`latest` was read {len(readings)} times, one a second. The frame rate and the sensors"
        " are the means of those readings. The service delay is over every frame scored in that"
        " time."
        + (
            ""
            if samples is None
            else " The report delay is over every such frame's service delay added to every"
            " camera delay above."
        ),
        "",
        "| Figure | Mean | Spread | Samples | Longest |",
        "| :--- | ---: | ---: | ---: | ---: |",
        reading("Frame rate", "rate_fps", " fps"),
        reading("Sensors", "sensors", ""),
        delay("Service delay", service),
        *report,
        "",
    ]


def _detector(detector: dict[str, Any] | None) -> str:
    if detector is None:
        return "none"
    if detector["state"] == "failed":
        return f"failed to load: {detector['reason']}"
    runs_on = f"{detector['engine']} on {detector['device']}"
    return f"{detector['model']}, {runs_on}" if "model" in detector else runs_on


def _mode(camera: dict[str, Any], rate: float | None) -> str:
    asked, got = camera.get("mode_asked"), camera.get("mode_got")
    if asked is not None:
        return _asked(asked)
    return "no frames" if got is None else _got(got, rate)


def _asked(mode: dict[str, Any]) -> str:
    return f"{mode['width']} × {mode['height']} at {mode['rate_fps']:g} fps"


def _got(mode: dict[str, Any], rate: float | None) -> str:
    size = f"{mode['width']} × {mode['height']}"
    return size if rate is None else f"{size} at {rate:.1f} fps"


def _name(latest: dict[str, Any]) -> str:
    """The sheet's file name: the camera, the mode and the processor."""
    camera = latest.get("camera", {})
    mode = camera.get("mode_asked") or camera.get("mode_got") or {}
    parts = [
        camera.get("model", "stream"),
        f"{mode.get('width')}x{mode.get('height')}",
        f"{mode['rate_fps']:g}fps" if "rate_fps" in mode else "",
        latest.get("processor", {}).get("cpu", ""),
    ]
    return "-".join(_slug(part) for part in parts if _slug(part)) + ".md"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _ms(ms: float) -> str:
    return f"{ms:.1f} ms"


def _area(text: str) -> Area:
    """The area in ``--area``'s ``x,y,width,height``."""
    try:
        x, y, width, height = (int(part) for part in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("give x,y,width,height in whole frame pixels") from None
    return Area(x, y, width, height)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="spec-sheet",
        description="Write a setup's spec sheet, from a computer whose screen faces the camera.",
    )
    parser.add_argument("base_url", help="the URL that latest, flip and setup sit under")
    parser.add_argument(
        "--screen", help="the name of this computer's screen, which flips; needed unless --no-flips"
    )
    parser.add_argument("--firmware", help="the camera's firmware version, as read elsewhere")
    parser.add_argument(
        "--out",
        type=Path,
        default=_OUT,
        help=f"the folder to write the sheet to, {_OUT} by default",
    )
    parser.add_argument(
        "--flips",
        type=int,
        default=_FLIPS,
        help=f"how many times the screen flips, {_FLIPS} by default; the first gives no delay",
    )
    parser.add_argument(
        "--area",
        type=_area,
        help="x,y,width,height: the area of the frame, in frame pixels, that the screen covers;"
        " the middle quarter of the frame by default",
    )
    parser.add_argument(
        "--samples",
        type=Path,
        help="finish the sheet from this samples file of an earlier run, with no flipping",
    )
    parser.add_argument(
        "--window",
        type=int,
        default=_WINDOW_S,
        help=f"how many seconds to read the running service, once a second, {_WINDOW_S} by default",
    )
    parser.add_argument(
        "--no-flips",
        action="store_true",
        help="flip no screen, and leave the camera delay and the report delay unmeasured",
    )
    args = parser.parse_args(argv)
    try:
        if args.no_flips:
            path = finish_sheet(
                args.base_url, args.screen, args.firmware, args.out, None, window=args.window
            )
        elif args.screen is None:
            parser.error("--screen is required without --no-flips")
        elif args.samples is None:
            path = write_sheet(
                args.base_url,
                args.screen,
                args.firmware,
                args.out,
                TkScreen(),
                flips=args.flips,
                window=args.window,
                area=args.area,
            )
        else:
            answers = _read_samples(args.samples)
            path = finish_sheet(
                args.base_url, args.screen, args.firmware, args.out, answers, window=args.window
            )
    except urllib.error.HTTPError as refused:
        sys.exit(f"spec-sheet: {refused}: {refused.read().decode()}")
    except OSError as error:
        sys.exit(f"spec-sheet: {error}")
    print(path)
