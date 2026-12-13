"""`python -m tc49.recorder` — every message on the bus, appended to a file.

Subscribes `tc49/#` and writes one line per message (`journal.py`). It
publishes nothing and reads no documents, so of `lib/startup.py`'s order it
takes only the broker: it records from the moment it connects, and the broker
hands it every retained row first, each recorded with `retained: true`.

A paho client of its own, which keeps an empty frame and one that is not JSON.
It rejoins a broker that comes back and is handed the retained rows again.
"""

import contextlib
import signal
from pathlib import Path

from paho.mqtt import client as paho
from paho.mqtt.enums import CallbackAPIVersion
from paho.mqtt.properties import Properties
from paho.mqtt.reasoncodes import ReasonCode

from tc49.lib.mqtt import QOS, address
from tc49.lib.startup import command_line
from tc49.recorder.journal import Journal

CLIENT_ID = "tc49-recorder"
OUT = Path("/var/lib/tc49/bus.jsonl")


def recording(host: str, port: int, journal: Journal) -> paho.Client:
    """A client on its way to the broker that records into `journal` once its
    loop runs."""

    def on_connect(
        client: paho.Client,
        userdata: object,
        flags: paho.ConnectFlags,
        reason_code: ReasonCode,
        properties: Properties | None = None,
    ) -> None:
        if not reason_code.is_failure:
            client.subscribe("tc49/#", qos=QOS)

    def on_message(
        client: paho.Client, userdata: object, message: paho.MQTTMessage
    ) -> None:
        journal.record(message.topic, bool(message.retain), message.payload)

    client = paho.Client(CallbackAPIVersion.VERSION2, protocol=paho.MQTTv311)
    client.on_connect = on_connect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.connect_async(host, port)
    return client


def main() -> None:
    parser = command_line(
        prog="python -m tc49.recorder",
        description="Append every message on the bus to a file, one JSON line each.",
        store=False,
    )
    parser.add_argument(
        "--out", type=Path, default=OUT, help=f"the file to append to ({OUT})"
    )
    args = parser.parse_args()
    try:
        host, port = address(args.broker)
    except ValueError as refused:
        parser.error(str(refused))
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    journal = Journal(args.out)
    client = recording(host, port, journal)
    try:
        with contextlib.suppress(KeyboardInterrupt):
            client.loop_forever(retry_first_connection=True)
    finally:
        client.disconnect()
        journal.close()


if __name__ == "__main__":
    main()
