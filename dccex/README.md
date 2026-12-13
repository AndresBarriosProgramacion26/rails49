# dccex

The dcc-ex project: the UI for the command station, and the two processes that
talk to it.

`CommandStation-EX` is the firmware, a fork of upstream DCC-EX's. This is ours.

## What is here

The repository was stood up on 2026-09-21 for the effort that moves
`src/tc49/dccex` and `src/tc49/dccex_usb` out of `control` and writes the UI on
top of them.

- **`dccex-usb`**, the mirror: the process that holds the serial device. It
  opens the cable and mirrors it on TCP 2560, so the translator, JMRI and
  hand-held throttles are all clients of the port and coexist. It is also the
  only thing that can write firmware onto the station, because writing flash
  means owning the port. **It is here** — `src/dccex_usb`, copied out of
  `control`, off the bus and answering on its own face
  ([the page](docs/dccex_usb/README.md),
  [ADR-0001](docs/adr/0001-the-mirror-leaves-the-bus-for-a-face.md),
  [SOURCE.md](src/SOURCE.md)).
- **`dccex`**, the translator. It turns the layout interface's desired values
  into the station's `<…>` bytes and reports what it hears back on the bus.
  **It is here** — `src/dccex`, moved out of `control`, on the bus through
  `control`'s `tc49` package and a client of the mirror's port
  ([the page](docs/dccex/README.md),
  [ADR-0014](docs/adr/0014-the-translator-is-on-the-bus-through-controls-package.md),
  [SOURCE.md](src/SOURCE.md)).
- **The UI**, served under the box's door at `https://dccex.$BOX_DOMAIN`, and
  on the UI port at `http://<hostname>.local:8082`, `http://<address>:8082`,
  `http://$BOX_DOMAIN:8082` and `http://dccex.$BOX_DOMAIN:8082`
  (installation#53). It lists the firmware releases, flashes one, and shows
  the serial conversation with a box to type into. **The page is here and the
  work pane is full** (#3, #5–#9): `ui/` holds the band, the rail and a work
  pane the rail picks a **view** in — the **tile**s and the **monitor** under
  them, the releases, the railroad's **script**, or the **journal** (#169,
  #185, #266) — built by
  node inside its own image and served by nginx out of it, drawing in the look
  rules from its first commit. The whole of what is on it is written down
  ([the page](docs/ui/README.md)). The mirror's face is what it talks to, on
  that same label under `/dccex-usb` and behind the same certificate
  ([ADR-0004](docs/adr/0004-the-face-reaches-a-browser-through-the-door-and-never-the-lan.md)):
  that face carries the releases the configured source lists, writes one onto
  the station when the page names its tag, reads and applies the railroad's
  script in `control`'s store, which a browser on that origin cannot reach
  ([ADR-0015](docs/adr/0015-the-script-is-a-railroads-document-in-the-store.md)
  d.5), and carries the station's conversation both ways on a **stream** the
  page opens on its own origin — one more client of the mirror's port and not
  a second mirror
  ([ADR-0007](docs/adr/0007-the-monitors-stream-is-one-more-client-of-the-mirrors-port.md)).
  Whether the railroad can spare its station is the operator's to answer: the
  page sequences and confirms, and nothing in the app checks
  ([ADR-0006](docs/adr/0006-the-operator-is-the-only-guard-on-a-flash.md)).

The words this repository uses are in [GLOSSARY.md](GLOSSARY.md). The gate is
`./scripts/check.sh`, one command, and it needs no hardware, no Docker daemon
and no node — `uv` and an environment, and the first run in a fresh one
downloads `pyright`'s own toolchain before it can check anything. The three
checks that do need a daemon — the page's image built and served, the compose
project brought up, served and taken down, and the mirror's image run with a pty
for a device and 2560 dialled against it — carry the `docker` marker, which
the gate does not collect; `uv run pytest -m docker` is how they are run, and
the workflow runs them in a job of its own that a pull request requires, where a
missing daemon is a failure rather than a skip (#53, #54, #56, #15). The checks
that put the page's own functions through a bare node carry a `node` marker
beside it, are kept out of the gate the same way, and are run in a job of their
own for the same reason (#101).

## What the UI talks to

Two things. `dccex-usb`'s own face, on the UI's origin, behind the same door,
for everything about the command station
([ADR-0008](docs/adr/0008-the-page-talks-to-the-face-and-reads-the-build-off-the-banner.md)).
And the bus: the page asks `layout` for track power, and reads the power state
and the railroad's name
([ADR-0017](docs/adr/0017-the-band-asks-layout-for-power.md),
[ADR-0020](docs/adr/0020-the-band-has-a-stop-press.md)).

Every reading about the station is made of what the station said, decoded on
the page: the **build** is the `G-` field of the banner and is blank whenever
the **link** is down, and a line the **decoder** does not know is shown raw
with no gloss rather than guessed at
([ADR-0009](docs/adr/0009-the-decoder-is-a-pure-function-and-an-unknown-line-gets-no-gloss.md)).
What asks an idle station to say any of it is the page, on its own schedule,
as a throttle would — the mirror gains a face and a page and still originates
nothing
([ADR-0010](docs/adr/0010-the-page-polls-and-the-mirror-originates-nothing.md)).
The **band** has a power toggle and a STOP press, and both publish
`tc49/layout/power_wanted`. The toggle's guard is `layout` and then the
operator; `layout` applies a stop whatever the run
([ADR-0017](docs/adr/0017-the-band-asks-layout-for-power.md),
[ADR-0020](docs/adr/0020-the-band-has-a-stop-press.md)). The flash sequence's
own step is the only press that cuts power at the station.

One origin carries both: the page takes the label and the face is the same
label under a path prefix the door strips, so the monitor's stream is `wss://`
on the page's own origin and a page from anywhere else is refused. A browser
reaches the face through the door and never the LAN, which is what
[ADR-0004](docs/adr/0004-the-face-reaches-a-browser-through-the-door-and-never-the-lan.md)
decides; 2560 goes on being published raw for JMRI and the throttles, and the
page on the stream is one of its clients like they are
([ADR-0007](docs/adr/0007-the-monitors-stream-is-one-more-client-of-the-mirrors-port.md)).

## How it gets on the box

One **image**, built from this repository's source at one commit and named by
it, which the mirror and the translator run as. The name never moves, so
what a box is running is a commit anybody can read off it; a deploy writes
down what it replaced, where a person on the box can `tail` it; and going back
to the one before is a command naming that commit rather than a digest
recovered by hand
([ADR-0005](docs/adr/0005-the-image-is-named-by-the-commit-it-was-built-from.md),
[the mirror's page](docs/dccex_usb/README.md)). The UI is a second image and
not that one — `deploy/ui.Dockerfile`, node to build and nginx to serve, under
the same naming rule — because a page shares neither the lock file nor the
esptool pin the Python apps do, and the box that serves it has Docker and no
node. `compose.yaml` carries that one server and the service the door dials and
nothing else, because the one thing it has to do is come up from a clean clone.
The stack a **box** runs is that file and `compose.box.yaml` together: the
mirror beside the page, the command station's device mapped in, 2560 published
raw, the shared network the door dials containers on declared external, `/mqtt`
on the page's host routed to `control`'s broker for the band's power button, and
the box's own declaration required rather than defaulted, so a box the
installation has not been run on stops with a sentence naming
`/etc/rails49/box.env`. A box with a name adds `compose.https.yaml`: the routers
on HTTPS, whose host rule and certificate need that name. `scripts/deploy.sh` is
what brings the three up there — one ssh, a pull, a clean tree, the image built
under the commit, and a line appended to the record.

What differs from box to box is in `/etc/rails49/dccex.env`, beside
`box.env`. It holds no secret, is written by hand, and may be empty:

- `DCCEX_STATION_DEVICE`: the station's path on the host.
- `DCCEX_STORE_URL`: `control`'s store.

Each has a default in `compose.box.yaml`.

The stack is started with `--env-file /etc/rails49/box.env --env-file
/etc/rails49/dccex.env`, and the deploy adds the clone's `.env`, which names
the commit. A box with no `dccex.env` is refused by the deploy with a sentence
naming the file.

The first time that happened on the layout box it was a **cutover** and not
a deploy, #16, which followed [the cutover page](docs/cutover.md) — the
order, the abort signal, going back, and the checks. 2560 is served there by
this repository's mirror.

## Licence

MIT. The Python moves in from `control` unchanged, and the firmware's GPLv3
stays in `CommandStation-EX` where it belongs.

## The decisions

- [ADR-0008](https://github.com/rails49/rails49/blob/main/docs/adr/0008-the-dcc-ex-ui-and-its-python-share-a-repository-of-their-own.md)
  — why this repository exists and what builds it
- [ADR-0002](https://github.com/rails49/rails49/blob/main/docs/adr/0002-a-ui-talks-to-the-bus-the-store-and-its-own-apps-face.md)
  — what a UI may talk to, and what a private face is
- [ADR-0001](https://github.com/rails49/rails49/blob/main/docs/adr/0001-a-ui-of-its-own-is-about-something-other-than-the-loaded-railroad.md)
  — why this is a UI of its own and not a view of `control`'s
- [control
  ADR-0065](https://github.com/rails49/rails49/blob/main/control/docs/adr/0065-the-app-that-owns-the-device-flashes-it.md)
  and
  [ADR-0066](https://github.com/rails49/rails49/blob/main/control/docs/adr/0066-the-link-is-the-station-answering-not-the-socket-being-open.md)
  — flashing, and what the link means
