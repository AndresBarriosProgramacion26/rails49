"""``python -m occupancy_service``: start the parts from the command line, and stop them on a
signal.

The README's Run section says what refuses the process and what does not.
"""

import argparse
import logging
import math
import signal
import sys
import time
from pathlib import Path
from typing import Any, get_args

from classifier.runtime import Engine

from occupancy_service import models
from occupancy_service.capture import Capture, CaptureSettings
from occupancy_service.corpus import REMOTE, Corpus
from occupancy_service.engine_choice import AUTO
from occupancy_service.l1 import L1Loop, L1Settings
from occupancy_service.power import PowerGate, PowerSettings
from occupancy_service.profile import ProfileError, shipped_names
from occupancy_service.publisher import Publisher, PublisherSettings
from occupancy_service.railroad import (
    PLACEHOLDER,
    RailroadFollower,
    RailroadSettings,
    railroad_source,
)
from occupancy_service.row import FRAMES
from occupancy_service.server import LiveServer, ServerSettings
from occupancy_service.setup import folder_beside, read_processor

_log = logging.getLogger("occupancy_service")

_PROG = "occupancy-service"
_WAKE = 1.0  # Seconds between looks for a signal that came just as the main thread went to sleep.


class _Refused(Exception):
    """What stops the process from starting. The message is the one line it says about that."""


def _port(text: str) -> int:
    if not text.isdecimal() or int(text) > 65535:
        raise argparse.ArgumentTypeError(f"{text!r} is not a port")
    return int(text)


def _broker(text: str) -> tuple[str, int]:
    """``<host>:<port>``. A bracketed IPv6 host keeps its colons and loses its brackets."""
    host, _, port = text.rpartition(":")
    host = host.removeprefix("[").removesuffix("]")
    if not host or _port(port) == 0:
        raise argparse.ArgumentTypeError(f"{text!r} is not <host>:<port>")
    return host, int(port)


def _seconds(text: str) -> float:
    """A finite number above 0, as ``PUT detect-every`` takes."""
    try:
        seconds = float(text)
    except ValueError:
        seconds = math.nan
    if not (math.isfinite(seconds) and seconds > 0):
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of seconds above 0")
    return seconds


def _threads(text: str) -> int:
    """A whole number above 0."""
    if not text.isdecimal() or int(text) == 0:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number above 0")
    return int(text)


def _folder(text: str) -> Path | None:
    """A folder, or none for an empty value, as compose passes an unset setting."""
    return Path(text) if text else None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m occupancy_service",
        description="Publish each sensor's occupancy from one archive and one camera.",
    )
    parser.add_argument(
        "--archive",
        required=True,
        help="the archive, a folder or a .r49 file. {railroad} in it is the loaded railroad's name",
    )
    parser.add_argument(
        "--camera",
        required=True,
        help="the camera: a device, e.g. /dev/video0, or the URL of an MJPEG stream",
    )
    parser.add_argument(
        "--broker",
        required=True,
        type=_broker,
        metavar="HOST:PORT",
        help="the MQTT broker, retried until it answers",
    )
    parser.add_argument(
        "--profile",
        action="append",
        help=f"an active profile: {' or '.join(shipped_names())}. Repeat it for more than one",
    )
    parser.add_argument("--address", help="the address to serve HTTP on")
    parser.add_argument("--port", type=_port, help="the port to serve HTTP on")
    parser.add_argument(
        "--engine", choices=(*get_args(Engine), AUTO), help="what runs the model, or auto"
    )
    parser.add_argument("--device", help="the device the engine runs the model on, or auto")
    parser.add_argument(
        "--frame-rate",
        type=float,
        help="the frames per second to ask a device. A stream's source sets its own",
    )
    parser.add_argument("--detector-engine", help="what runs the detector's model, or auto")
    parser.add_argument("--detector-device", help="the device that engine runs it on, or auto")
    parser.add_argument(
        "--detector-threads",
        type=_threads,
        metavar="N",
        help="the most threads a detector run uses",
    )
    parser.add_argument(
        "--detect-every",
        type=_seconds,
        metavar="SECONDS",
        help="the seconds the detector waits after each run",
    )
    parser.add_argument(
        "--combine-l0",
        action="store_true",
        help="combine the detector's L0 with the classifier's L1. Absent: L1 is the classifier's",
    )
    parser.add_argument(
        "--power-topic",
        help="control's track power row on the broker: scoring pauses while it reads off",
    )
    parser.add_argument(
        "--corpus",
        type=_folder,
        metavar="FOLDER",
        help="the folder of the box's copy of the corpus, cloned there when it is empty",
    )
    parser.add_argument(
        "--corpus-remote", default=REMOTE, metavar="URL", help="the repository the copy clones"
    )
    return parser


def _given(**values: Any) -> dict[str, Any]:
    """The flags that were given, so that the rest keep their dataclass's default."""
    return {name: value for name, value in values.items() if value is not None}


def _one_line(error: BaseException) -> str:
    return " ".join(str(error).split()) or type(error).__name__


def _l1_settings(args: argparse.Namespace) -> L1Settings:
    """The loop's settings, from the flags. The detector runs when the image holds its model."""
    detector = _given(
        detector_model=models.DETECTOR if models.DETECTOR.exists() else None,
        detector_engine=args.detector_engine,
        detector_device=args.detector_device,
        detector_threads=args.detector_threads,
        detect_every=args.detect_every,
    )
    archive = None if PLACEHOLDER in args.archive else args.archive
    return L1Settings(
        archive,
        **_given(engine=args.engine, device=args.device),
        **detector,
        combine_l0=args.combine_l0,
    )


def _built(
    args: argparse.Namespace,
) -> tuple[Capture, L1Loop, Publisher, RailroadFollower | None, LiveServer, Corpus | None]:
    """Every part, with none started, so a refusal leaves no ``ffmpeg`` and no thread behind. The
    ``LiveServer`` comes last because making it binds the port. With ``{railroad}`` in the path,
    the loop starts with no archive, and the follower opens one."""
    try:
        capture = Capture(
            CaptureSettings(None, device=args.camera, **_given(frame_rate=args.frame_rate))
        )
        loop = L1Loop(_l1_settings(args), capture, camera=capture.use)
    except Exception as error:  # What r49.load raises for a URL is the HTTP library's to choose.
        raise _Refused(f"cannot read the archive {args.archive}: {_one_line(error)}") from error
    host, port = args.broker
    shipped = shipped_names()
    for name in args.profile or ():
        if name not in shipped:
            only = " and ".join(shipped)
            raise _Refused(f"cannot use the profile {name}: the service ships only {only}")
    profiles = _given(profiles=tuple(args.profile) if args.profile else None)
    try:
        publisher = Publisher(PublisherSettings(host, port, **profiles), loop)
        source = railroad_source(publisher.profiles)
    except ProfileError as error:
        raise _Refused(f"cannot use a profile: {_one_line(error)}") from error
    railroad = (
        None
        if source is None
        else RailroadFollower(RailroadSettings(args.archive, source, host, port), loop)
    )
    corpus = None if args.corpus is None else Corpus(args.corpus, args.corpus_remote)
    processor = read_processor()
    settings = ServerSettings(**_given(address=args.address, port=args.port))
    try:
        server = LiveServer(
            settings,
            loop,
            publisher.last_messages,
            None if railroad is None else railroad.name,
            args.archive,
            capture,
            processor,
            folder_beside(args.archive),
            folder_beside(args.archive, FRAMES),
            corpus,
        )
    except (OSError, UnicodeError) as error:  # A host name too long for IDNA is a UnicodeError.
        raise _Refused(
            f"cannot bind {settings.address}:{settings.port}: {_one_line(error)}"
        ) from error
    return capture, loop, publisher, railroad, server, corpus


def _serve(args: argparse.Namespace) -> None:
    """Runs the parts until a signal raises ``KeyboardInterrupt``."""
    capture, loop, publisher, railroad, server, corpus = _built(args)
    gate = (
        None
        if args.power_topic is None
        else PowerGate(PowerSettings(args.power_topic, *args.broker), loop)
    )
    try:
        capture.start()
        loop.start()
        if gate is not None:
            gate.start()
        if railroad is not None:
            railroad.start()
        publisher.start()
        if corpus is not None:
            corpus.start()
        server.start()
        _log.info("serving %s on port %d", args.archive, server.port)
        while True:
            time.sleep(_WAKE)
    finally:
        # A second signal must not cut this short, or it would leave ffmpeg behind.
        for number in (signal.SIGTERM, signal.SIGINT):
            signal.signal(number, signal.SIG_IGN)
        if gate is not None:
            gate.stop()
        if railroad is not None:
            railroad.stop()
        server.stop()
        publisher.stop()  # While the loop runs, as it reads the sensors for ``service stopped``.
        loop.stop()
        capture.stop()


def main(argv: list[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # SIGINT too, as a process started in the background has it ignored.
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, signal.default_int_handler)
    try:
        _serve(args)
    except KeyboardInterrupt:
        pass
    except _Refused as refused:
        print(f"{_PROG}: {refused}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
