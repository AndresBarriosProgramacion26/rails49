# rails49

The words used in more than one rails49 folder. Each folder in the
[glossary map](#glossary-map) keeps a `GLOSSARY.md` of its own for its own
words. Every entry links to the doc that
owns it ([ADR-0025](docs/adr/0025-each-fact-has-one-owner-and-an-adr-is-written-after-its-decision-has-run.md)).

## Language

**UI**:
A page a browser loads by an address of its own, about a subject of its own:
the landing page, an installation page, `occupancy`, the control UI, the dcc-ex
UI and JMRI's. The control UI is `control`'s browser app; its package keeps the
name `ui`
([ADR-0001](docs/adr/0001-a-ui-of-its-own-is-about-something-other-than-the-loaded-railroad.md)).
_Avoid_: surface, frontend, app (a deployment unit in `control`)

**View**:
`control`'s word, owned by its
[ADR-0038](https://github.com/rails49/control/blob/main/docs/adr/0038-the-ui-is-one-app-with-views-of-one-railroad.md).

**Loaded railroad**:
`control`'s word, owned by its
[GLOSSARY.md](https://github.com/rails49/control/blob/main/GLOSSARY.md), **Railroad**.

**Box**:
The computer an installation runs on, with the apps on it. Text a person
reads on a page calls it the **server**; code, ADRs and docs say box. What a
box runs on is installation's
[README](https://github.com/rails49/installation#what-a-box-runs-on).
_Avoid_: host, machine

**Installation**:
One person's running copy of the project: a box, the name it is reached at,
its certificate, the documents in its store and the UIs it serves. It names the
box, not the railroad loaded on it
([ADR-0024](docs/adr/0024-each-ui-has-an-origin-of-its-own-at-a-label-or-a-ui-port.md),
[ADR-0009](docs/adr/0009-the-door-and-the-page-are-the-installations-in-a-repository-of-their-own.md)).
_Avoid_: deployment, instance, site (which is a compose profile in `control`)

**Installation page**:
The page at an installation's own name that lists the UIs the box serves
([ADR-0024](docs/adr/0024-each-ui-has-an-origin-of-its-own-at-a-label-or-a-ui-port.md),
[ADR-0009](docs/adr/0009-the-door-and-the-page-are-the-installations-in-a-repository-of-their-own.md)).
Not the **landing page**, the project's page at the apex of `rails49.org`,
which names no installation.
_Avoid_: home page, index, dashboard, portal

**Installation release**:
The numbered set of every stack's images, tested together, that a box runs.
A box runs the stacks it declares from one installation release. Say it in
full outside `installation`; in `dccex` a release is a firmware's
([#71](https://github.com/rails49/.github/issues/71)).
_Avoid_: version, tag, deployment, release (outside `installation`)

**Pin**:
The one version a folder takes of something outside the repository: the r49
packages, or a model's files. How each pin moves is
[docs/PINS.md](docs/PINS.md). A sibling folder is taken by path and is no pin.
_Avoid_: dependency version, lock

**Bump PR**:
The pull request that moves the r49 pin to a new r49 release
([docs/PINS.md](docs/PINS.md#r49)).

**Model**:
A trained network: its files and the JSON file beside them, published under a
model tag in the repository that trains it
([docs/MODELS.md](docs/MODELS.md)).
_Avoid_: weights, checkpoint

**Model tag**:
The tag that publishes one model, apart from the runtime's `vX.Y.Z`. A
consumer pins a model by its model tag
([docs/MODELS.md](docs/MODELS.md)).
_Avoid_: model release, model version

**Label file**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Sensors file**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Reference image**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Pose**:
`occupancy`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md).

**Door**:
The one thing in front of everything a browser reaches on a box. It holds the
certificate for every label under the installation's name and sends each
request to the UI that label belongs to
([ADR-0009](docs/adr/0009-the-door-and-the-page-are-the-installations-in-a-repository-of-their-own.md)).
_Avoid_: edge proxy, ingress, gateway, reverse proxy (what it is made of, not
what it is)

**Cloud copy**:
A copy of a UI served from the cloud rather than by an installation. It reaches
no installation's data
([ADR-0024](docs/adr/0024-each-ui-has-an-origin-of-its-own-at-a-label-or-a-ui-port.md)).
_Avoid_: demo, hosted version, public version

**Face**:
The way in an app offers to clients that are not the bus: the store's HTTP
routes, and the socket and routes an app serves to its own UI. A face is
**shared**, which any UI may call, or **private**, which only its own UI calls
([ADR-0002](docs/adr/0002-a-ui-talks-to-the-bus-the-store-and-its-own-apps-face.md)).
_Avoid_: interface (the layout interface in `control`), endpoint, API, door
(the installation's, in front of every UI on a box)

**Counterparty**:
One of the things a UI talks to: the bus, the store's face, or its own app's
face. The browser's device APIs are not counterparties
([ADR-0002](docs/adr/0002-a-ui-talks-to-the-bus-the-store-and-its-own-apps-face.md)).
_Avoid_: backend, service, dependency

**Bus contract**:
What the bus promises and what may be published on it: the promises, the topic
rules, the event inventory, the payload schemas and the device vocabulary. It
is `control`'s and lives in
[`docs/BUS.md`](https://github.com/rails49/control/blob/main/docs/BUS.md)
([ADR-0006](docs/adr/0006-the-bus-contract-is-controls-and-travels-when-something-reads-it.md)).
_Avoid_: protocol, schema, API, SYSTEM.md (`control`'s whole system, of which
the contract is one part)

**Translator**:
A program that speaks one command station's language on one side and the
bus contract on the other. `dccex` is one; `jmri` will be one. `dccex`'s is the app that
turns the layout interface's desired values into the station's `<…>`
messages ([dccex/docs/dccex/README.md](dccex/docs/dccex/README.md#dcc-ex)).
_Avoid_: driver, adapter, gateway, bridge

**Detector**:
Two meanings. In `occupancy`, the model that finds cars in a frame
([its GLOSSARY.md](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md)).
In `control`, whatever reports on sensors and publishes its state on the bus
([its GLOSSARY.md](https://github.com/rails49/control/blob/main/GLOSSARY.md)).
_Avoid_: using it for `occupancy`'s UI, or for whatever reports `occupancy`'s
results
([ADR-0024](docs/adr/0024-each-ui-has-an-origin-of-its-own-at-a-label-or-a-ui-port.md))

**Sensor**:
Two meanings. In `occupancy`, a point on the layout where occupancy must be
reported, keyed by an id the person sets in the editor to the name the
controller knows
([its GLOSSARY.md](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md)).
In `control`, a point near a block end, `<block>.<end>`, which a report names
([its GLOSSARY.md](https://github.com/rails49/control/blob/main/GLOSSARY.md)).
_Avoid_: a translator mapping an `occupancy` id to `<block>.<end>`

**Report delay**:
The time from a train's head reaching the point a sensor watches to the
`occupied` report on the bus. It is a figure of the hardware that watches the
sensor, measured for each setup
([`tc49/layout/sensor`](https://github.com/rails49/control/blob/main/docs/BUS.md#event-inventory)).
_Avoid_: latency, lag

**Spread**:
How much report delay varies over repeated passes of a train: its 95th
percentile minus its 5th.
_Avoid_: jitter, variance

**False occupied**:
A report or a classifier's score of `occupied` with nothing at the point the
sensor watches, such as a hand reaching over the layout. In `control` it is
one cause of an unexplained reading
([its GLOSSARY.md](https://github.com/rails49/control/blob/main/GLOSSARY.md)).
_Avoid_: phantom (`detector`'s word for one frame), false positive

**False clear**:
A report or a classifier's score of `clear` while a train is at the point the
sensor watches, such as the gap between two cars.
_Avoid_: miss (`detector`'s word for one frame), false negative

**Held-out image**:
An image no model of the project is trained on. It never chooses which
weights to keep and never sets a threshold. It only measures a model, and the
same held-out images measure every model compared against one another. The
held-out list names them
([docs/MODELS.md](docs/MODELS.md#what-a-model-trains-on-and-is-measured-on)).
_Avoid_: test image

**Held-out list**:
r49's word, owned by its
[`GLOSSARY.md`](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Placement**:
r49's word, owned by its
[`GLOSSARY.md`](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Checked point**:
r49's word, owned by its
[`GLOSSARY.md`](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Position**:
`classifier`'s word, owned by its
[`GLOSSARY.md`](https://github.com/rails49/classifier/blob/main/GLOSSARY.md).

**Occupancy service**:
`occupancy-service`'s word, owned by its
[`GLOSSARY.md`](https://github.com/rails49/occupancy-service/blob/main/GLOSSARY.md).

**Live contract**:
`occupancy-service`'s word, owned by its
[`GLOSSARY.md`](https://github.com/rails49/occupancy-service/blob/main/GLOSSARY.md).

**Chrome**:
The band across the top and the rail down the left of a UI's page, drawn by
**look** ([ADR-0016](docs/adr/0016-the-chrome-comes-from-look.md)).
_Avoid_: header, toolbar, menu bar

**Band**:
The part of the chrome across the top of a UI's page. Its left holds the mark,
the UI name and what the UI is about; its right holds what is true of the whole
system the UI is about, then the gear and help
(look's [`docs/LOOK.md`](https://github.com/rails49/look/blob/main/docs/LOOK.md#convention)).
_Avoid_: header, top bar, nav, navbar, toolbar, title bar, status bar

**Help**:
look's word, owned by its
[`GLOSSARY.md`](https://github.com/rails49/look/blob/main/GLOSSARY.md).

**Mark**:
look's word, owned by its
[`GLOSSARY.md`](https://github.com/rails49/look/blob/main/GLOSSARY.md).

**UI name**:
look's word, owned by its
[`GLOSSARY.md`](https://github.com/rails49/look/blob/main/GLOSSARY.md).

**Rail**:
The part of the chrome down the left of a UI's page. It carries what the
current view offers, and its first group switches views. It is never the
track's steel
(look's [`docs/LOOK.md`](https://github.com/rails49/look/blob/main/docs/LOOK.md#convention)).
_Avoid_: sidebar, side nav, nav, navbar, drawer, menu, toolbar, the rails (the
track's steel), strip (the rail on a short window)

**Look**:
The package `@rails49/look`, which draws every rails49 UI's chrome. Its values
and what they mean are in look's
[`docs/LOOK.md`](https://github.com/rails49/look/blob/main/docs/LOOK.md)
([ADR-0016](docs/adr/0016-the-chrome-comes-from-look.md)).
_Avoid_: look rules (formerly: the copied values and convention), style guide,
design system, theme (which is Shoelace's light or dark)

**Reference copy**:
A file a repository holds verbatim, with the commit it came from, only so a
test can compare against it. Nothing imports it and no build reads it
([ADR-0006](docs/adr/0006-the-bus-contract-is-controls-and-travels-when-something-reads-it.md)).
_Avoid_: vendored copy, snapshot, fixture (which is test data a test reads as
input)

**Failure**:
A condition on the railroad or in a program that holds until it clears or a
person repairs it: a silent sensor, a link down, a broken lock-table rule.
Not a bad payload, which arrives once and is dropped. What each kind does is
[docs/OPERATING.md](docs/OPERATING.md).
_Avoid_: fault, error, outage, crash (say collision, or that a program
stopped)

**Out of use**:
What a failure takes while it holds: a block, a transit, a train or the whole
railroad. Nothing is granted to it until use resumes. What each failure takes
is [docs/OPERATING.md](docs/OPERATING.md).
_Avoid_: blocked, disabled, failed

## Glossary map

Every folder that has a glossary. `testing`, `rails49.org` and `jmri` have
none. `r49` is a repository of its own; its glossary is
[r49's](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

| Folder | Glossary |
| --- | --- |
| `classifier` | [classifier/GLOSSARY.md](classifier/GLOSSARY.md) |
| `control` | [control/GLOSSARY.md](control/GLOSSARY.md) |
| `dccex` | [dccex/GLOSSARY.md](dccex/GLOSSARY.md) |
| `detector` | [detector/GLOSSARY.md](detector/GLOSSARY.md) |
| `installation` | [installation/GLOSSARY.md](installation/GLOSSARY.md) |
| `look` | [look/GLOSSARY.md](look/GLOSSARY.md) |
| `occupancy` | [occupancy/GLOSSARY.md](occupancy/GLOSSARY.md) |
| `occupancy-service` | [occupancy-service/GLOSSARY.md](occupancy-service/GLOSSARY.md) |
