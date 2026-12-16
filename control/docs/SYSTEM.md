# System

The app is organized as completely independent components. Although an
implementation detail, a (Docker) container is a good mental model for a
component. The current ones are the asset store, the scheduler, the
dispatcher, the layout interface and the UI; the hardware
translators under the layout interface already join them
([ADR-0043](adr/0043-the-layout-interface-is-a-core-app-and-hardware-hangs-under-it-by-address.md)),
and others will. This page and [BUS.md](../../bus/docs/BUS.md) define the contracts they
meet over.

Communication is by MQTT events and REST requests exclusively. Each component
declares the events and requests it responds to and emits. An event addressed
to a component does not include the source, in the topic or in the payload:
that information is irrelevant, and may not be disclosed, so no undesired
dependency on it can arise. Exceptions to this rule may arrive and will need
special handling; none is known today.

Events are generic, never particular to one component. A hardware translator
gets no events of its own, only things like power on or off, or a locomotive's
speed and direction — events any of a million hardware solutions could respond
to, including ones not yet invented. The simulator simulates a subset of the
app's features and adds no requirement of its own to any contract
([ADR-0030](adr/0030-the-physical-railroad-is-the-normative-binding.md),
[ADR-0047](adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).

For example, the **dispatcher** accepts the `request_submitted` topic from the
`ui`, the `scheduler`, and any other scheduler introduced later, without any
change to its implementation.

To implement one component you need this page, [BUS.md](../../bus/docs/BUS.md) — the bus
contract, every topic and every payload — and at most one internals doc
([dispatcher/INTERNALS.md](dispatcher/INTERNALS.md) for the dispatcher).
Nothing here requires another component's internals. Terminology follows
[GLOSSARY.md](../GLOSSARY.md). The contract decisions are recorded in
[ADR-0008](adr/0008-bus-contract-is-the-mqtt-safe-intersection.md),
[ADR-0009](adr/0009-layout-interface-owns-time.md), and
[ADR-0010](adr/0010-asset-store-serves-coarse-read-only-documents.md).

## Overview

```mermaid
flowchart TB
    store["asset store — CRUD contract<br>drawing + roster documents — read-only, snapshot"]
    scheduler["scheduler"]
    dispatcher["dispatcher"]
    curves["curves"]
    layout["layout interface"]
    bus["bus: tc49/#"]
    ui["ui<br>gestures out, everything in"]

    store <-.->|"get, list, put a timetable"| scheduler
    store <-.->|"get, list"| dispatcher
    store <-.->|"get, list"| layout
    store <-.->|"get, post a measurement, put a decoder"| curves

    scheduler <--> bus
    dispatcher <--> bus
    curves <--> bus
    layout <--> bus
    ui <--> bus
```

- **Scheduler** — the one writer of requests. It composes a person's gestures
  into requests, and submits the scenario's requests whole at the start of a
  run, in the file's order.
- **Dispatcher** — admits requests, chooses routes, and grants moves without
  deadlock ([DISPATCH.md](dispatcher/DISPATCH.md),
  [SAFETY.md](dispatcher/SAFETY.md)). Right after each grant it sends the
  command that moves the train.
- **Curves** — keeps each locomotive's timed passes in the store and
  publishes its speed curve, which `layout` turns a speed into a fraction
  with, and runs decoder setup.
- **Layout interface** — the seam to whatever runs the track. Sensor
  readings come out; turnout and throttle commands go in. It works out
  how fast each train it drives runs. A simulator
  implements it, and so does the physical binding.
- **Asset store** — serves the drawing a layout derives from and the
  railroad's roster. It is not on the bus, because it answers queries and the
  bus does not.
- **UI** — the panel and the throttle a person drives from. It watches the bus
  and writes
  **gestures** on the browser-writable topics of the inventory
  ([BUS.md](../../bus/docs/BUS.md#event-inventory)). A gesture is not a request: it names a
  train and where to put it, and the scheduler composes the request
  ([ADR-0036](adr/0036-the-scheduler-is-an-app-the-panel-is-a-view.md)).

These are **roles, not implementations**. Each names a boundary that different
implementations can sit behind unchanged. The simulator and a hardware adapter
publish the same layout topics, and a future scheduling UI or freight
generator publishes the same schedule topics as the scheduler does now.

One turn of the machine (ADR-0047):

1. The scheduler submits a request — the scenario's requests at the start of a
   run, a person's gesture whenever it lands.
2. The dispatcher admits it and sweeps: it chooses routes, locks them, and
   publishes granted moves, each followed by a `move`. It sends `align` for
   each transit as it locks it, so the points are thrown before the move
   over it is granted.
3. The layout interface executes the `move` and reports what its sensors read: the head
   into the next block, then the tail off the last one.
4. The later of the two readings releases the origin block and the transit,
   ends the move, and the sweep it triggers grants whatever that freed.

The trace tap watches all of it.

## The bus

The bus contract is [BUS.md](../../bus/docs/BUS.md): what the bus promises and the four rules
that govern its topics, the event inventory and every payload schema, time and
the stamp that orders a state topic, and the device vocabulary the hardware
under the layout interface speaks. It is normative, and the footprints below
are written in its terms: a rule cited by number below is one of its four.

## Asset store

The store holds the documents a run is built from, behind a CRUD contract
that says nothing about how they are kept
([ADR-0010](adr/0010-asset-store-serves-coarse-read-only-documents.md)). The
contract has two bindings. Components read through a Python library over the
YAML files of [DRAWING.md](store/DRAWING.md) and [LAYOUT.md](store/LAYOUT.md).
Authoring tools and the panel reach the same store over HTTP — `tc49 serve`,
`src/tc49/store/server.py`:

    GET  /drawings              list the railroads
    GET  /drawings/<name>       one drawing, whole
    PUT  /drawings/<name>       create or replace it
    POST /review                what a drawing means: the derived layout, explained
    GET  /layouts/<name>        the layout that drawing derives to
    GET  /rosters/<name>        one railroad's roster, whole
    PUT  /rosters/<name>        create or replace it
    GET  /rosters/<name>/trains its trains, each with its length, functions
                                (name and mode, none that is `off`),
                                whether it carries a camera, its first
                                locomotive's model, its cars' addresses
                                and its colour
    GET  /catalogue             the models the installation knows, by key
    GET  /catalogue/<name>      one model, whole
    PUT  /catalogue/<name>      create or replace it
    DELETE /catalogue/<name>    delete it and its photo, if no roster uses it
    GET  /catalogue/<name>/photo that model's photo, as the JPEG it is
    PUT  /catalogue/<name>/photo create or replace it
    GET  /decoders              every decoder's record, by address
    GET  /decoders/<addr>       one decoder, whole
    PUT  /decoders/<addr>       create or replace it
    POST /decoders/<addr>/measurements add one measurement, keeping the
                                newest of its bin of fraction (LAYOUT.md)
    GET  /scripts/<railroad>    the translator script that railroad carries
    PUT  /scripts/<railroad>    create or replace it
    GET  /clocks/<railroad>     the start time and speed-up that railroad keeps
    PUT  /clocks/<railroad>     create or replace them
    GET  /settings/<railroad>   the settings that railroad keeps
    PUT  /settings/<railroad>   create or replace them
    GET  /timetables/<railroad> the names of that railroad's timetables
    GET  /timetables/<railroad>/<name> one timetable, whole, or its file's
                                text to `Accept: application/yaml`
    PUT  /timetables/<railroad>/<name> create or replace it
    DELETE /timetables/<railroad>/<name> delete it
    POST /railroads/<from>/copy its drawing, roster, script, clock, settings
                                and timetables under the name `{"to": …}`
                                gives; 409 where that is taken
    DELETE /railroads/<name>    its drawing, roster, script, clock, settings,
                                timetables and scenarios; 409 where it is
                                loaded, or where the backup made first fails
    GET  /loaded                the railroad the store records as loaded, or ""
    PUT  /loaded                record which railroad is loaded
    GET  /installation          the installation's settings; 404 where none
    PUT  /installation          create or replace them
    GET  /backup                what backup can do here, what it needs, the
                                repository the store is `inside`, if any, and
                                the `railroads` each backup holds
    PUT  /backup                turn automated backup on or off
    POST /backup/commit         back the store up now, and attempt a push
    POST /backup/restore        put the store back as a backup held it
    POST /backup/repository     back up to a repository the person made, by
                                its ssh address: adopt an empty one, bring
                                one's backups into an empty store, or move a
                                store backed up to an empty one — its branch
                                pushed there first, `origin` and the upstream
                                changed only once that worked
    POST /backup/key            replace the store's deploy key with a new one

`/loaded` and `/installation` are not routed to the page: only the layout
binding uses them, inside the compose network, so traefik and the vite dev
server leave them out.

**Two more routes sit beside those and are not the store's.** The camera app
answers the first ([#851](https://github.com/rails49/control/issues/851)); a
photo camera answers the second, and no app of this repository does
([#629](https://github.com/rails49/control/issues/629)):

    GET  /picture/<railroad>/<train>   the picture of the train's camera car,
                                       as it streams
    GET  /camera/snapshot              take one picture now

**And two the installation answers**, only on a box it runs on
([#745](https://github.com/rails49/control/issues/745),
[rails49/.github#32](https://github.com/rails49/.github/issues/32)):

    GET  /box                   whether this box can be turned off, and the update it offers
    POST /box/off               turn the box off

Every route the store serves is a store operation, which is why the server
lives in the store rather than in an app of its own
([ADR-0013](adr/0013-apps-are-deployment-units.md)). `review` is the one
route that is not CRUD: it takes an unsaved document and answers what it
derives to, so the editor holds no second copy of the derivation
([ui/EDITOR.md](ui/EDITOR.md)). `/rosters/<name>/trains` is the other
derivation the browser reads: what the run views read, and a path of its own
because `GET` and `PUT` on the document have to be inverses
([#388](https://github.com/rails49/control/issues/388)). A timetable is the
one document of a railroad that is deleted on its own. For the rest,
`DELETE /railroads/<name>` takes the railroad whole, backing the store up
first where it is a repository so a restore brings it back
([#1073](https://github.com/rails49/control/issues/1073)). A scenario is on no
route at all (below).

The `/timetables` routes are one railroad's timetables
([#1345](https://github.com/rails49/control/issues/1345)), each the document
[LAYOUT.md](store/LAYOUT.md) describes. The list is `{"timetables": [<name>,
…]}`, sorted, and empty for a railroad with none. A `PUT` is a **400** where
the document does not pass the shape check, or where its `layout` or
`timetable` is not the railroad or the name in the path. A `GET` of a file
that fails either check is a **400** too, and a `GET` or a `DELETE` of one
that is not there is a **404**. A `GET` whose `Accept` names
`application/yaml` answers the file's bytes as stored, under that type
([#1381](https://github.com/rails49/control/issues/1381)); its 400 and 404
are the same JSON errors. The railroad is not checked for a drawing. The
scheduler reads, writes and deletes a timetable, and the page reads the
list, one document and one file's text, and deletes. Copying a railroad
copies its timetables, each with `layout` naming the copy, and a name that
has a timetable already is taken. Deleting a railroad deletes its
timetables.

`/layouts/<name>` is the derivation **the apps** read. Each of the scheduler,
the dispatcher and the layout interface takes a `Layout` at construction, and
in its own process none of them can import the store to derive one
([ADR-0013](adr/0013-apps-are-deployment-units.md),
[ADR-0059](adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md)
decision 5), so the store serves the layout its drawing derives to, as the
document [LAYOUT.md](store/LAYOUT.md) describes. Read-only: a layout is
derived and never authored, and what an editor writes is the drawing
([ADR-0015](adr/0015-drawing-is-the-source-of-truth.md)). A railroad with no
drawing is a **404**; a drawing that is there and is invalid is a
**422** carrying the refusal, which is work in progress rather than a bad
request — the same fault the editor reads out of `review` and draws, said to
a caller that has nothing to run on. `src/tc49/lib/documents.py` is the
client: it reads this route, `/rosters/<name>` and `/catalogue` by name off a
base URL and answers a `Layout` and a `Roster`, retrying with backoff while
the store is not up. An app started before the store is an ordinary state and
not a fault, said on stderr and never absorbed
([ADR-0050](adr/0050-broken-hardware-is-reported-never-worked-around.md)),
which is what lets the deployment carry no `depends_on`.

**Every route is refused to a page on another origin.** A request carrying an
`Origin` header that is neither the server's own `Host` nor a loopback host —
a page served from the machine the store runs on, which is what vite's proxy
makes the app look like — is answered 403, and no
`Access-Control-*` header is sent on any reply. The app reaches these routes
on its own origin — through vite's proxy in development, through the proxy
that serves the page on a layout server — so nothing it does is a cross-origin
request. A request with no `Origin` is a native client and goes through: the
LAN is still the trust boundary and a browser is not on it
([ADR-0055](adr/0055-a-browser-is-not-on-the-lan-and-the-store-refuses-it.md),
[ADR-0057](adr/0057-one-origin-rule-and-both-faces-read-it.md),
[ADR-0042](adr/0042-the-edge-terminates-tls-and-the-lan-is-the-trust-boundary.md)).

- **Backup is git, driven and not owned**
  ([ADR-0053](adr/0053-backup-drives-git-and-does-not-own-it.md),
  [store/BACKUP.md](store/BACKUP.md)). The six routes above commit, push,
  restore, adopt and renew the key; the app never runs `git init`, never makes
  a branch or a remote and never resolves a conflict, so a store that is not a
  repository is a normal state that says what it needs. It becomes one by
  **adopting** an empty repository the person made on github.com:
  `POST /backup/repository` takes its address, the store clones it and moves
  the clone's `.git` under the documents already there, which become the
  first backup ([#355](https://github.com/rails49/control/issues/355)). The
  same route is every other way of changing where backup goes
  ([#688](https://github.com/rails49/control/issues/688)): an empty store given
  a repository with backups takes the latest of them, switch and all; a store
  that is a repository, given an empty one, pushes its whole history there and
  then points its remote at it, the address changing only once the push
  worked. A store with documents and a repository with backups are never
  merged — refused in words naming both — and an address not in ssh form is
  refused before anything is cloned, an https one answered with its ssh form.
  `POST /backup/key` replaces the deploy key pair and answers with the new
  public half, refused where the store has nowhere to keep a key or is inside
  another repository
  ([#693](https://github.com/rails49/control/issues/693)). The push goes out under a deploy key the store makes for
  itself where it was given somewhere to keep one (`tc49 serve --keys`), named
  on every push whatever the repository's config holds, with the upstream set
  on the first push of a branch that has none;
  `GET /backup` shows the public half in `key` for the person to paste into
  that one repository's deploy keys, and `remote` says where the copy goes.
  `key` is null where there is none to push with — nowhere to keep one, and a
  private half this store cannot read, which `needs` tells apart in words
  ([#443](https://github.com/rails49/control/issues/443)).
  Every refusal — git's, and the one over a dirty tree — comes back inside a
  200 with `ok` false and git's own words in `said`, because each of them is
  a state of somebody's machine that the UI has to read out rather than a bad
  request.
  The switch is a document of the installation, `backup.yaml` in the store, so
  automated backup stays on across the restart that follows turning it on.
  Beside it is `loaded.yaml`, the railroad the layout binding last loaded,
  which it writes and reads back as it starts so that a reboot comes up on
  the same railroad
  ([ADR-0072](adr/0072-the-railroad-is-loaded-from-a-settings-dialog-and-the-store-records-which.md)),
  and `installation.yaml`, the installation's settings, the throttle
  silence, the sensor silence and the arrival allowance, which the layout
  binding reads once as it starts and writes when a person sets one
  ([#1132](https://github.com/rails49/control/issues/1132),
  [#1149](https://github.com/rails49/control/issues/1149),
  [#1188](https://github.com/rails49/control/issues/1188)). Its
  `report_delay`, in seconds from 0 to 1, 0 where it says none, is entered
  by hand and no person's setting changes it
  ([#1847](https://github.com/rails49/rails49/issues/1847)).
  `GET /backup` also answers how far behind the copy off the machine is, in
  `copy`: how many backups the remote has not been given — every one on the
  branch where a remote has no upstream — how long the oldest has been waiting
  and whether that is longer than a day, and `copy.refused`, whether the
  remote answered the last push this process made with a refusal rather than
  not at all. It answers `oversize`, the files under the store over 50 MiB,
  which backup leaves out, sorted and named as `outstanding` names them
  ([#1545](https://github.com/rails49/control/issues/1545)). It answers
  `inside`, the repository the store is inside where that is not the store
  itself and null otherwise,
  and each listed backup's `railroads`, the railroads it holds. A restore
  leaves `backup.yaml` and `loaded.yaml` as they are — a load since the last
  backup does not refuse one — commits at once under a message naming the
  backup it came from, and asks for a push; a press asks for a push whether
  or not automated backup is on. The store checks nothing about placed trains,
  track power or the loaded railroad — it hears nothing from the bus — and the
  UI wears those conditions. Adopting, moving and cloning wait on the network
  on the thread serving them, under the push's deadline, because the person
  who pressed is waiting for the answer; every other route leaves the push to
  the store's own timer, so an unreachable remote costs a save nothing.

- **Five document types** — `drawing`, `roster`, `scenario`, the catalogue's
  `model` and a railroad's `script` — each fetched and stored whole. Symbols, wires, trains and requests live inside a
  document and cannot be addressed on their own. A layout is **derived** from
  a drawing at `get` rather than being a document type of its own
  ([ADR-0015](adr/0015-drawing-is-the-source-of-truth.md)), so a railroad has
  one committed description and not two.
- **A scenario belongs to the harness and is not served over HTTP** —
  `tc49 bench` and `bench/replay.py` read one off disk through the
  library binding, and no browser can reach one
  ([#171](https://github.com/rails49/control/issues/171)). The two document
  types a run is built from are the other two.
- **A railroad owns its roster** — the cars it has and the trains made up from
  them, kept beside its drawing and under the same name
  ([ADR-0039](adr/0039-a-train-may-be-off-the-layout.md)). A railroad with no
  roster file owns no trains yet, which is the state a drawing made this
  morning is in. Being on the roster is what makes a train **known**, and a
  person's placement is what puts it on the rails. A train nothing places
  comes up **off the layout**. **The drawing and the roster are the whole of
  what a run is built from** (#171). It is **writable over HTTP**, and that is
  what completes the flow the app exists for: draw a railroad, save it, make
  up a train and put it on. A train's entry names **either a car or a model**
  — `cars` holds identified stock, and ten identical hoppers are named by
  their model where they are used
  ([ADR-0061](adr/0061-stock-with-nothing-of-its-own-is-named-by-its-model.md)).
  A `PUT` is the whole document, so a roster arriving without a car is that
  car removed and there is no `DELETE`
  ([#388](https://github.com/rails49/control/issues/388)). A train names at least
  one entry: an empty `cars` list is refused, so a roster the store takes is
  always one `/rosters/<name>/trains` can answer
  ([#412](https://github.com/rails49/control/issues/412)).
- **A railroad carries its translator script** — the text a translator loads
  to speak to that railroad's command station, one per railroad, kept beside
  its drawing as `layouts/<railroad>.script.py` and **writable over HTTP**
  ([ADR-0043](adr/0043-the-layout-interface-is-a-core-app-and-hardware-hangs-under-it-by-address.md)).
  The store keeps it and reads none of it: it does not parse, compile or run
  the text, and what it refuses is the shape of the document — a body that is
  not an object, a `script` naming another railroad than the path does, a
  `text` that is not a string. Whether the script compiles is settled where it
  is authored, and one that does not is still one somebody can save and come
  back to. A railroad with no script is a **404**, where a railroad with no
  roster file answers an empty roster: owning no stock is a state the screen
  that writes the first car has to read, and a translator handed nothing has
  nothing to run. Both callers are apps rather than pages — the translator that
  loads the script, and the face that edits it, each `dccex`'s and
  reaching `store:8765` over `rails49`, the box's shared network — so these
  two prefixes are on no proxy in front of a page, no browser reaches one, and
  the origin rule below is untouched
  ([ADR-0055](adr/0055-a-browser-is-not-on-the-lan-and-the-store-refuses-it.md)).
  There is no `DELETE`, as for every document but a model, and no `ETag`: a translator
  holding a script compares the text itself
  ([#586](https://github.com/rails49/control/issues/586)).
- **The catalogue is the installation's, and it is writable over HTTP** — the
  models it knows, one document per model, named for itself and read by every
  railroad on the box: a model is what a product is, and a product does not
  become a different product on another layout
  ([ADR-0045](adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)).
  One file per model is what keeps two entries independently editable and a
  backup's `git diff` readable. A car names a model and is complete only
  against one, so a box with no catalogue is a box where no roster can be
  written at all, and `PUT /catalogue/<name>` is what makes the first one
  ([#392](https://github.com/rails49/control/issues/392)). The routes answer
  the documents as written rather than the merged models a roster is read
  against, because what reads them is the screen that edits them.
  `DELETE /catalogue/<name>` removes a model and its photo, and **a model a
  roster uses is refused**: every `layouts/*.roster.yaml`, whichever railroad
  is loaded, is read as written for a car or a train entry naming it, and the
  400 names each place — `model 'Ae 6/6' is used by railroad 'demo': car
  'Ae 6/6 11401'; railroad 'station-2': train 'IC 721'` — so a person knows
  what to change ([#976](https://github.com/rails49/control/issues/976)).
  **A model's photo hangs below its document** and is kept
  as `catalogue/<name>.jpg` beside it, backed up with the rest of the store;
  the document names no photo, so a model has one exactly where the file is
  there. The two photo routes are the only ones the store serves whose body is
  not JSON — `image/jpeg` both ways, the bytes stored as they arrive and
  answered as they were stored — and a model with no photo is a **404**
  ([#626](https://github.com/rails49/control/issues/626)). **Which body is not
  JSON is the route's to say**, and neither the shape of a path nor the shape
  of a document: `photo` is a document name like any other, so
  `/drawings/photo`, `/catalogue/photo`, `/rosters/photo` and `/scripts/photo`
  are a drawing, a model, a roster and a script named `photo`, read and
  written as JSON like their neighbours, and a model document with a `jpeg:`
  field is answered as the document it is. The photo of a model named `photo`
  is `/catalogue/photo/photo`
  ([#635](https://github.com/rails49/control/issues/635)).
- **The camera car's picture is the camera app's, and the store never
  answers it** — `GET /picture/<railroad>/<train>`, `<railroad>` and
  `<train>` one percent-encoded level each, is the picture of the camera the
  train carries, relayed from the camera's MJPEG stream on the LAN, which a
  page on the app's TLS origin cannot reach itself
  ([ADR-0082](adr/0082-the-camera-cars-picture-is-relayed-by-the-camera-app.md)).
  The app reads the railroad's roster from the store on every request and
  takes the train's `camera` (`lib/roster.py`), the URL of the camera's
  stream, which it asks with `GET` and Basic auth, so the next request after
  an edit reads the new one. **404** with no body where the store has no such
  railroad, the roster no such train or the train no camera, and for any
  other path or method; **502** with no body where the camera sends no first
  frame within 5 s — unreachable, refusing, answering anything but 200, a 401
  included, or silent. A **200** is sent once the first frame is in hand:
  `application/octet-stream` with `Cache-Control: no-store`, the body laid out
  as `multipart/x-mixed-replace; boundary=frame` (WebKit fails a `fetch` of
  that type, #955), each part `image/jpeg` with its `Content-Length` and one JPEG as the camera
  sent it. It ends when the camera's stream ends or the camera goes 5 s
  without a frame, and nothing reconnects: a page asks again, with a query
  string if it must, which is ignored. One connection per camera URL however
  many requests read it, each request handed the newest frame and a slow one
  skipping frames rather than holding anything up, and the connection closed
  10 s after its last reader leaves. No `Access-Control-*` header: on a box
  the `camera` container claims `/picture` on `control.$BOX_DOMAIN`, and in
  development vite proxies it to `http://127.0.0.1:8767` ([DEPLOY.md](DEPLOY.md)).
- **The photo route is a photo camera's, and the store never answers it** —
  `GET /camera/snapshot` takes one picture now. The responder is not code of
  this repository, and none exists yet: a photo camera is an image of its own,
  and a different camera is a different image answering the same route. A **200**
  carries `image/jpeg`, the picture as the camera took it, and any other
  status means no picture — there is nothing else for a caller to read out of
  it. No body and no parameters: a camera's own settings are its environment
  rather than the route's. No `Access-Control-*` header either, because the
  browser reaches it on its own origin, as it reaches the store's routes — on
  a box the photo camera's stack claims `/camera` on `control.$BOX_DOMAIN` with a
  door label of its own, the way the store's container claims its paths, and
  in development vite proxies `/camera` to `http://127.0.0.1:8766`, the port a
  photo camera listens on ([DEPLOY.md](DEPLOY.md)). What fetches it is the stock
  view, which puts the picture on a model
  ([#631](https://github.com/rails49/control/issues/631)).
- **The box routes are the installation's, and the store never answers
  them** — `GET /box` answers **200** with `{"can_turn_off": true}` or
  `false`, and the page reads only a 200 whose JSON body has
  `can_turn_off` `true` as yes; any other answer, or none, is no. The same
  body's `update` is the release the box's status page offers to update to,
  or null; the page reads it only where it is a string
  ([rails49/installation#147](https://github.com/rails49/installation/issues/147)).
  `POST /box/off` answers **202** once the box is turning off, and any other
  status with one line of plain text, which the settings dialog shows as
  written. Both are on the page's own origin, as the store's routes are. A
  development machine at `localhost` has no installation and vite proxies
  no `/box`, so vite's own page answers under a 200 and reads as no. What
  fetches them is the settings dialog's Shutdown section, and the band for
  `update` ([ui/EDITOR.md](ui/EDITOR.md)).
- **A name is the id** — `crossover-yard` for a railroad and its roster, and
  `crossover-yard/meet`, qualified by layout, for one of the harness's
  scenarios. The verbs are `get`, `put` (create or replace a whole document),
  `delete` and `list` (all railroads, or the scenarios of one). There is no
  partial update.
- **Components only read** — the scheduler, dispatcher and layout
  interface call `get` and `list` and nothing else. Writing belongs to
  authoring tools. A timetable is the scheduler's exception: it writes the
  loaded one's document at each change to it ([#1352](https://github.com/rails49/control/issues/1352)). What is true during a run is on the bus and what happened
  is in the trace, so a scenario that changed when it was run would no longer
  be a fixture a benchmark could repeat.
- **Read once per build** — an app reads the store when a railroad is built
  under it, and not again until the next build: assets do not change under a
  build. The contract has no way to announce a change and the bus carries no
  asset-change event, so a change to the track plan partway through one would
  invalidate routes the dispatcher had already committed to and locks it
  already held. A build is what `tc49/layout/state/railroad` names — its
  `name` and its `at`, which the binding of the layout interface sets once
  per build — so another railroad named, or the one loaded **named again**
  through `tc49/layout/railroad_wanted`, is every app reading the store
  afresh, only while track power is off
  ([#696](https://github.com/rails49/control/issues/696),
  [Track power](#track-power)). That is
  how the apps reach a store a restore changed; a republication of the same
  build is not a build, and nothing is read again on it. Nor is a row saying
  `built: false`, a railroad named whose drawing is not a valid drawing
  ([ADR-0085](adr/0085-the-editor-saves-when-it-is-left-and-a-railroad-can-be-named-without-being-built.md)).
  The one read between builds is of the roster: the dispatcher's, for a
  placement naming a train it has not got, and `layout`'s, for an accepted
  placement or a take naming one. Each is one attempt, adding the trains the app lacks and changing none
  it has
  ([ADR-0092](adr/0092-an-app-reads-the-roster-again-for-a-train-it-has-not-got.md)).
- **The store validates and consumers derive** — `get` never returns an
  invalid document. The store checks the schema, and the references a document
  makes: that a scenario's layout exists, that the blocks it names exist, and
  that a connection's endpoints are real block ends. It checks at whichever
  verb the document came in through. `put` rejects an invalid document, and
  the YAML binding runs the same validator at `get`, because its
  documents are hand-authored files that never passed through `put`. The
  layout derived from a drawing is validated too, which catches a bug in the
  derivation. A mistyped end is then reported when the document loads rather
  than as a `KeyError` partway through a run. Everything else is derived by
  the consumer: the conflict matrix by inversion
  ([ADR-0006](adr/0006-conflicts-declared-by-inversion.md)), terminal blocks,
  arrival-end expansion and fit pruning.
- **A document holds only what a document can hold** — text, finite numbers,
  booleans, nothing, lists and mappings, which is what every binding of this
  contract can carry. The YAML binding reads a hand-written date
  as the text it was typed as, so `bought: 2026-10-05` is `"2026-10-05"` to
  the Python library and over HTTP alike, and refuses a value further out in
  YAML's vocabulary — `!!binary`, a set — naming the file it read, the way it
  refuses a document that does not validate. Over HTTP both are the 400 a
  wrong document gets: a reply the face could not serialise ended the request
  with nothing at all, so one hand-edited file blanked the catalogue screen
  ([#641](https://github.com/rails49/control/issues/641)).
  **A number is a finite number**: `.inf`, `-.inf` and `.nan` are refused the
  same way, because they reach every binding as the tokens `Infinity`,
  `-Infinity` and `NaN`, which JSON's own readers reject — and a request body
  holding one of those tokens is a body that is not JSON
  ([#649](https://github.com/rails49/control/issues/649)). It is the value and
  not the spelling that is refused, so a number written as a numeric literal
  the double it is read into cannot hold — `1e400` — is a body that is not
  JSON either: the face accepts no document it would then refuse to serve
  ([#654](https://github.com/rails49/control/issues/654)).

## Track power

Who may change track power, what each value means, and what each app does
with it. Payloads are in [BUS.md](../../bus/docs/BUS.md#payload-schemas) and the device rows
in [BUS.md](../../bus/docs/BUS.md#device-vocabulary).

1. `tc49/layout/state/power` says whether a train may move. It is retained
   and reads `on`, `draining` or `off`. Its one writer is the binding of the
   layout interface that is running, `layout` or the simulator, and the
   binding publishes it as it starts
   ([ADR-0041](adr/0041-the-layout-says-whether-a-train-may-move-and-the-run-holds-when-it-may-not.md),
   [ADR-0070](adr/0070-the-simulator-obeys-the-bands-power-presses.md),
   [ADR-0078](adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
2. A person asks for power on `tc49/layout/power_wanted`, with the same three
   values, and the dispatcher asks for `draining` on a fault. Any client may
   publish it, and the page publishes it to the broker directly. A command
   that cannot be read is dropped, `stopped` among them
   ([ADR-0074](adr/0074-a-person-commands-track-power-and-it-is-cut-when-layout-goes-silent.md),
   [ADR-0059](adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md),
   ADR-0078).
3. `layout` answers a command by writing `tc49/layout/state/wanted/track`,
   `on` or `off`, and whatever supplies power acts on that row. No app expects
   a particular kind of hardware, and `layout` does not check that the power
   went away (ADR-0074, [#232](https://github.com/rails49/control/issues/232)).
4. A command is applied when it arrives. Nothing buffers it (ADR-0074,
   [#243](https://github.com/rails49/control/issues/243)).
5. The hardware reports the supply on `tc49/layout/state/device/track` as `on`
   or `off`, with an optional free-text `reason`. There is one railroad-wide
   value. Power districts do not reach the bus, and a district the hardware
   cut by itself is named in `reason`
   ([ADR-0063](adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md),
   ADR-0059,
   [ADR-0050](adr/0050-broken-hardware-is-reported-never-worked-around.md),
   [#601](https://github.com/rails49/control/issues/601)).
6. `layout` folds `state/power` from the supply. It reads the supply's value
   while every `device/link/<id>` it has ever heard reads `up`, and `off`
   otherwise, so a station that stops answering reads `off`. A frame on either
   row that cannot be read counts as `off` (ADR-0059 decision 7,
   [ADR-0066](adr/0066-the-link-is-the-station-answering-not-the-socket-being-open.md),
   [#181](https://github.com/rails49/control/issues/181)).
7. `off` is the emergency stop. It is applied at once in every state, whatever
   is moving, and `state/power` reads `off` from that moment until the next
   `on`, over whatever the fold says (ADR-0078).
8. `draining` is answered only while `state/power` reads `on`, and dropped
   otherwise. The supply stays on, nothing is written to the hardware, and
   `state/power` reads `draining` until the drain ends, no hardware being
   able to report one (ADR-0063). The drain ends in `off`, as rule 7, the
   first moment `tc49/dispatch/state/moving` reads `false`; at the press,
   where it already does. A `moving` row that cannot be read, and no row at
   all, counts as a train moving. `on` during a drain ends it (ADR-0078,
   [ADR-0062](adr/0062-track-power-is-cut-only-when-nothing-is-moving-and-the-layout-checks.md)).
   Each `off` sets the driving mode `manual` and `layout` states it on
   `state/driving`; a drain still running leaves the mode alone. `on` leaves
   the mode as it stands, so a person who switched to `automatic` while the
   power was `off` gets `automatic`
   ([#1848](https://github.com/rails49/rails49/issues/1848)).
9. On `on`, `layout` writes its speed limit to each train with a move
   outstanding and no throttle that it was driving when the cut came, so a
   train a cut left between blocks finishes its move, in `manual` too, and
   then waits for a person. In `automatic` it writes every train with a move
   outstanding and no throttle. The trains a throttle holds carry on at the
   speed the person sets (ADR-0078 decision 6,
   [ADR-0079](adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)
   decision 8, [#1848](https://github.com/rails49/rails49/issues/1848)).
10. Before an applied `off` goes out, a press or the end of a drain, `layout`
    writes `0.0` to every retained `wanted/traction` row
    ([#435](https://github.com/rails49/control/issues/435)).
11. `layout` acts on a `move` while `state/power` reads `on` or `draining`,
    and keeps one that arrives while it reads `off` until power reads `on`
    again. It then acts on it under the same checks (ADR-0062,
    [#438](https://github.com/rails49/control/issues/438), ADR-0078
    decisions 4 and 6, [#862](https://github.com/rails49/control/issues/862)).
12. Rule 11 reads `state/power` as `layout` states it, so a `move` arriving
    after a cut is kept while the station still reports the supply live
    (ADR-0062, #438).
13. At start-up `layout` writes `wanted/track: off` and `state/power: off`,
    then `0.0` to every retained `wanted/traction` row. `wanted/point` keeps
    its retained value and replays it. Until the first press `state/power` is
    the fold's. After that `layout` writes `off` only when asked, or at the
    end of a drain it was asked for (ADR-0074,
    [ADR-0054](adr/0054-the-railroad-comes-up-at-rest-and-points-replay.md)).
14. The dispatcher routes, grants and locks only while power reads `on`. On
    any other value nothing new is granted, a train under way stops in the
    block its granted move takes it into, and every signalled end shows
    `stop`. A move already granted runs to its sensor whatever the power.
    Power reading `on` again runs a sweep, so the press itself routes
    ([ADR-0078](adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md),
    [#822](https://github.com/rails49/control/issues/822)).
15. A `state/power` payload that cannot be read counts as `off`
    (ADR-0041, #181).
16. The panel's off press drains. It publishes `power_wanted: draining` and
    keeps no wait of its own: the binding switches the supply off once
    `tc49/dispatch/state/moving` reads false (ADR-0078,
    [#828](https://github.com/rails49/control/issues/828)).
17. In the UI the power toggle asking for `off` is that drain. Asking for `on`
    is refused while the loaded railroad has unsaved edits and power is off.
    The toggle and the stop sign are both dead in that case, while the station
    has not reported power, and while the broker is not answering
    ([ADR-0073](adr/0073-the-chrome-comes-from-look.md) decision 4,
    [ADR-0071](adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)
    decision 6). How the controls look and what they say is in
    [ui/PANEL.md](ui/PANEL.md) and [ui/EDITOR.md](ui/EDITOR.md#the-band).
18. The simulator answers `power_wanted` by the same rule, kept in
    `tc49.lib.power`, and starts `off`. Having no hardware, it states the last
    `on` or `off` it applied, with a held `draining` over it. It starts a
    move while power reads `on` or `draining`, and keeps one that arrives
    while the supply is off until it is on again, when the move starts if
    its train still stands at the near end. A transit under way follows the
    supply, as a train on steel does: a drain leaves the supply on, so it
    runs to its sensors, and while the supply is off it advances none and
    goes on with the time it had left when power returns. The bench publishes
    `power_wanted: on` before a run (ADR-0070, #752,
    [#832](https://github.com/rails49/control/issues/832),
    [#863](https://github.com/rails49/control/issues/863)).
19. `layout` and the simulator answer `tc49/layout/railroad_wanted` only while
    `state/power` reads `off`. A binding with no railroad loaded answers it
    whatever the power reads. The UI asks for power off before it loads,
    creates or copies a railroad, restores a backup, or saves the loaded
    railroad
    ([ADR-0060](adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md),
    ADR-0070 decision 5, ADR-0071 decisions 4 and 5,
    [ADR-0072](adr/0072-the-railroad-is-loaded-from-a-settings-dialog-and-the-store-records-which.md)
    decision 4, [#564](https://github.com/rails49/control/issues/564)).
20. The Edit view does not open while power is `on` or `draining`, and power
    coming on moves an open one to the run view
    ([EDITOR.md](ui/EDITOR.md#track-power-freezes-the-drawing)).
21. `layout` publishes `tc49/layout/alive_confirmed` once a second while it is
    built on a railroad. Each translator that drives trains, and any device on
    the bus that cuts track power, cuts it when that event stops. Beyond that
    cut a person stops the railroad when the software cannot (ADR-0074).
    The simulator publishes it in `layout`'s place, and the scheduler
    and dispatcher each say the same on a topic of their own. While
    the loaded railroad is built, the band names any of the three apps the
    page has not heard for 3 s. That is the one place an app being down is
    handled; every other rule may assume each app is running
    ([#1113](https://github.com/rails49/control/issues/1113)).
22. After an `off` no point position can be trusted, because the accessory
    decoders lose power too. Every grant sets its points again. A point thrown
    by hand while power is off is stored and moves when power returns
    (ADR-0041, ADR-0054,
    [ADR-0068](adr/0068-a-person-throws-a-point-and-the-dispatcher-drops-it-on-a-lit-road.md)).

## Interruptions

Three failures look alike and differ in who still holds the truth. Naming
them apart keeps a page reload from being treated like a power cut
([ADR-0032](adr/0032-a-joining-client-is-served-the-runs-retained-state.md)).

- A **rejoin** is a client reconnecting to a run that never stopped. Nothing
  was lost: the dispatcher holds the truth, and the client catches up from the
  retained state the broker holds ([BUS.md](../../bus/docs/BUS.md#the-bus)).
- A **restart** is the apps coming back up while the rails stayed as they
  were. What is lost is the dispatcher's lock table, which no sensor can give
  back because sensors are anonymous. So placement is seeded before the first
  sensor event, from the retained `state/allocation`, or from the saved copy
  of it when the broker has none, or by a person placing every train again
  where there is neither ([Dispatcher](#dispatcher)). A restart contains a
  cold start: the restart is the process coming back, the cold start is the
  state being rebuilt.
  A broker restart is a restart of every app: the broker holds nothing
  afterwards, so each app ends and comes back rather than rejoining, and
  the placement and facing come from the saved copy
  ([BUS.md](../../bus/docs/BUS.md#the-bus)).
- **Recovery** is coming back after the layout lost power. Everything a
  restart loses is lost, and what was believed is now suspect: a train that
  stalled in a tunnel gets lifted out by hand. As after a restart, the
  placement and facing come from the saved copy when the broker has none, so
  trains come back where they were placed. A person checks them against the
  layout before turning track power on, and moves or removes any train that
  is wrong. Nothing flags a restored train that is no longer in its block:
  a dispute is only a sensor reading `occupied` that no train explains, and
  the detectors cannot see two trains swap between two occupied blocks.

A load under another name clears the saved copy a few seconds after the
store records the new railroad, so a box power cut in that gap, or a
dispatcher down during the load, can bring the old placements back where
block and train names match, and a person checks the panel before turning
track power on.

Three other things sit beside them and are none of them:

- A **cold start** is an app clearing the retained rows it owns and building
  them again, with no process restarting. It happens on the way up and each
  time a person loads another railroad
  ([BUS.md](../../bus/docs/BUS.md#layout)). Every restart contains one; not every cold start
  is a restart.
- An app that is up with no railroad **stands**. That is a state, not
  something that happened: nothing was lost, and the app is built on the first
  railroad named that the store can give
  ([layout/README.md](layout/README.md#the-command-line)).
- An **emergency stop** or a **power off** leaves the apps up throughout, so
  nothing is lost and nothing is recovered ([Track power](#track-power)).
  Power off is not recovery: the apps' picture is only as stale as the steel
  that stopped moving. What is lost is a train granted a move when the supply
  went. It is stranded between blocks, and no sensor will say where it
  stopped.

## Component footprints

Each component in terms of those contracts — [BUS.md](../../bus/docs/BUS.md) and the store
above: what it reads from the store, what it subscribes to, what it publishes,
and the responsibility that accounts for exactly that much and no more.

### Scheduler

*Reads* the layout, and the loaded timetable's document after a restart.
*Writes* that document, and at a rename deletes the one under the old name.
*Subscribes* `tc49/dispatch/#` and `tc49/schedule/#` —
the gestures it responds to sit under its own name, and its own state topics
come back past it ignored — and `tc49/layout/state/clock` and
`tc49/layout/state/power`. *Publishes*
`request_submitted` on the dispatcher's topic, and the `state/exhausted`,
`state/facing` and `state/timetable` last-value topics.

The scheduler is the **one writer of requests**. Its sources are the three
[GOALS.md](GOALS.md#scheduling) lists: the loaded timetable, each entry
released when it is due; a person gesturing on the panel; and, later, a
generator inventing traffic. A run of the harness has one more, the
scenario's requests, submitted whole at the start of the run in the file's
order. They are sources inside one scheduler, not several publishers
([ADR-0028](adr/0028-the-scheduler-knows-where-trains-stand.md)). Which of
them a run has is configuration rather than a rule: a run an operator drives
has no requests from a scenario at all
([ADR-0036](adr/0036-the-scheduler-is-an-app-the-panel-is-a-view.md)).

From one of the scenario's requests the scheduler does one thing: it expands
the arrival ends, `to: [yard_e]` becoming `yard_e.A, yard_e.B`, which is
*syntax* and needs no layout. From a **gesture** it supplies the two fields
the gesture leaves out, the id and the departure end, and expands a bare block
in its `dest` the same way. It makes each request's
**id** from a single counter, in the order of the scenario's requests
(`<train>-1`, `<train>-2`), which is what a document's own order requires.
The id means nothing to a consumer and only has to be unique
([ADR-0033](adr/0033-a-request-id-is-unique-not-meaningful.md)). A run
carrying gestures makes no claim about that order — so a gesture's id takes
that same counter with a nonce the scheduler process mints once in between,
`<train>-<nonce>-<n>`, which is what keeps a restart of the scheduler alone
from re-minting an id the dispatcher is still holding. A benchmark run is one
of those: it replays its document as drags, and states the nonce rather than
minting one, which is what leaves its ids reproducible. The id is never
derived from a clock.

It **holds facing**, which is scheduler state
([ADR-0019](adr/0019-facing-is-scheduler-state.md)). A train's facing starts
at the placement the dispatcher accepts for it, and a **drag's departure end
is read off it** rather than being it — where the train has nothing in
flight. A drag of a train with a request in flight **chains** instead: it is
submitted `after` the latest of them with no departure end, and starts where
that one ends
([ADR-0080](adr/0080-the-waiting-requests-are-a-list-a-person-orders.md),
[#827](https://github.com/rails49/control/issues/827)). The departure end
is `lib`'s `departure_end` of the facing: the end the nose points at, or a
terminal block's one connected end where the nose is at the buffer
([#1489](https://github.com/rails49/control/issues/1489)). After that five
rules change facing, each for something the stock did. Routes are strict
pass-throughs, so a train that left nose-first faces away from the end it
entered through, in a terminal block too. A train **propelled**, pushed out
of the end its nose points away from, enters the next block tail-first and
faces the end it entered through. A reversal at rest turns it, and changes
its leading end with it (below). A train whose nose is at the buffer of a
terminal block is turned by the scheduler when a move out of that block by
its connected end is granted, as a reversal at rest turns it, and the move is
read against the turned facing: the train leaves nose-first and arrives facing
away from the end it came in by
([#1518](https://github.com/rails49/control/issues/1518)). This holds for
every grant, whoever wrote the request and whether it was chained. A train
is not turned on arrival, so one run nose-first into a terminal block keeps
its nose at the buffer until a move out is granted. Where the train holds the
facing it turns, the turned row goes out at the grant. Where the grant
overtook the allocation that records the arrival in the terminal block, the
turn goes out in the row after the one that moves the facing there. The turn
is not recorded. A train in its timetable start block facing the other run
than recorded is turned by the scheduler, as a reversal at rest turns it
(**Facing as recorded**, below). Committing to
a route changes nothing
([#295](https://github.com/rails49/control/issues/295)), and nor does a
grant but for the turn out of a terminal block: the first two rules are worked
out on `move_granted` and kept, and
the facing moves when `tc49/dispatch/state/allocation` names the train in the
block the move entered, the train's nose past the signal it left by
([#1025](https://github.com/rails49/control/issues/1025)). The dispatcher
publishes the allocation recording an arrival before any grant that arrival
leads to, so the facing `layout` signs the next `move` on has already moved
([#1038](https://github.com/rails49/control/issues/1038)). A restart reads
the kept facing off the retained allocation's `crossing` instead.

On a railroad run without sensors no `move_granted` is published: the whole
route is locked at once, a person drives the train, and the request completes
when the person says it has arrived
([#1314](https://github.com/rails49/control/issues/1314)). So the scheduler
also keeps the route each `route_chosen` names, until the request completes,
is rejected or is cancelled. At `request_completed`, where the train's facing
does not yet name the route's last block, the train takes the facing that
running the whole route gives: the first three rules applied to each transit
in turn. Where the facing already names that block, as after a run followed by
sensors, nothing changes. The `train_placed` the dispatcher publishes next
names the same block and so changes nothing either
([#1317](https://github.com/rails49/control/issues/1317)).

The scheduler publishes facing on a state topic that every view reads to draw the train's
direction arrow
([ADR-0032](adr/0032-a-joining-client-is-served-the-runs-retained-state.md))
and `layout` reads to give a speed its sign
([ADR-0052](adr/0052-layout-reads-facing-and-composes-the-sign-of-a-speed.md)).
The dispatcher does not read it: a request's departure end carries what it
needs, and may disagree with facing.
Keeping that up to date is why the scheduler reads the layout: `move_granted`
names a transit and the block entered but not the end entered through, so the
ends a transit joins have to come from somewhere.

Beside each facing it holds the train's **leading end**, `head` or `rear`
(GLOSSARY.md, **Leading end**;
[#1510](https://github.com/rails49/control/issues/1510)). A train placed
from off the layout gets `B-to-A` and `head`, and a train seeded by a
document starts with `head`. A placement of a train already on the layout
keeps its leading end, and a move changes the facing and never the leading
end. A train taken off loses both. A restart restores both from the retained
row; a train that row names in one map only, or with a leading end that is
neither word, has no facing. One message on `tc49/schedule/state/facing`
states both maps, and goes out when either changes.

**Turn around** arrives on `tc49/schedule/reversal_wanted`, naming the
train. A turn-round entry of the loaded timetable is applied the same way, by
the scheduler with no message on that topic
([#1515](https://github.com/rails49/control/issues/1515)). The train's facing
becomes the other run across its block and its leading end the other value,
in one message. It applies in every block, a terminal block included, where
the nose may then point at the buffer. Nothing is lifted, so the end the
decoder's forward points at stays where it is on the track, and a speed
`layout` writes for a move the way the arrow points takes the other sign. It is
dropped for a train the scheduler holds no facing for, for one with a
request in flight, whoever submitted it, and for one with a granted move it
has not yet been recorded at the end of, and a dropped one changes neither
fact.

**Front at other end** arrives on `tc49/schedule/leading_end_wanted`, naming
the train ([#1511](https://github.com/rails49/control/issues/1511)). The
train's leading end becomes the other value and its facing stays. It is for a
train put on the track the other way round. It is dropped where
`reversal_wanted` is: for a train the scheduler holds no facing for, for one
with a request in flight, whoever submitted it, and for one with a granted
move it has not yet been recorded at the end of. It adds no entry to a
timetable that records.

It **checks nothing**. Every check of whether a request makes sense — whether
the departure end is consistent, the `no_fit` and `no_entry` pruning, whether
the destination can be reached — belongs to the dispatcher at admission, so
one component decides feasibility rather than two. A gesture naming a train
that is not idle is composed and submitted like any other, and is answered
`wrong_origin` or queued.

A gesture it cannot compose into a request it **drops**. A gesture is the
first thing a browser writes and carries no id, so there is nothing to address
an answer to, and the frame is already a line in the trace
([ADR-0034](adr/0034-the-bridge-enforces-the-topic-the-dispatcher-the-payload.md)).
Like the dispatcher, it never raises on a bus payload.

A request that ends by **cancellation** is dropped like one that ends by
arrival or by rejection: the request and its destination go, and nothing is
re-submitted
([ADR-0049](adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)).
A destination that is still wanted is asked for again with `request_wanted` —
the gesture that ended it was a person's. Facing needs no case of its own:
`removed` is followed by `train_removed`, which already pops it, and
`displaced` by `train_placed`, which already recomputes it.

When the scenario's requests have all gone out it sets `exhausted`, which is
how a run knows it is over. Where a **`state/facing` value survived
a restart** it adopts that value, and a train the value does not name — or
names in a spelling this build refuses — has no facing until it is placed.
That value is **read** like any other payload: rule 4 does not exempt the
moment a retained one is read, and a value that states no facing map at all
leaves the scheduler starting as a cold start does, with its seed and no
restored facing, rather than refusing to start.

It **records** a person's drags as a **timetable**
([#1345](https://github.com/rails49/control/issues/1345), [#1352](https://github.com/rails49/control/issues/1352),
[GOALS.md](GOALS.md#scheduling)). Nothing is set up first. When power reads
`on`, no timetable is loaded, and it has read a clock row and an allocation
row, it makes one named `untitled`, which replaces a stored `untitled`. A
person makes one under another name with `tc49/schedule/timetable_wanted`
and `new`, taken while power reads `off`; it replaces a timetable of that
name, loaded or stored. A new timetable takes the clock's time of day,
rounded down to the minute, as its start, a `repeat` of one day, and as its
`trains` each train the allocation names in a block and the scheduler holds a
facing for, with that block and facing. It has no entries, Record is on and
it is `running` at once. The scheduler publishes `tc49/layout/clock_wanted`
with the clock's time of day to the second, on day 0, so the clock and the
timetable read the same numbers and the face does not move
([#1367](https://github.com/rails49/control/issues/1367)). While it records
and has no entries, a clock row that reads before the clock, or more than two
beats (2 × `speed_up` seconds) after it, moves the start to that row's time of
day rounded down to the minute, the clock to that time of day on day 0, and
the document is written. A row on day 1 or later also has the scheduler
publish `tc49/layout/clock_wanted` with that time of day on day 0
([#1371](https://github.com/rails49/control/issues/1371)).

While the timetable is `running` and Record is on:

- a drag the scheduler composes at clock time _c_ adds an entry at the
  start plus ((_c_ − start) mod repeat), rounded down to the minute, with the train and `to` as the gesture gave it, a bare block
  still bare. The entry is `out` in round ⌊(_c_ − start) / repeat⌋, 0 with
  the clock before the start, and carries the id of the request the drag
  made;
- a turn-round the scheduler applies adds an entry with `turn: true` that
  has `ended` in that round. A turn-round it drops adds nothing;
- a train on the layout that the timetable's `trains` does not name is added
  to `trains`, with the block the last allocation row names and the facing
  the scheduler holds for it, and the document is written. It is added
  where another train in `trains` starts in that block too. A turn-round
  that corrects its facing is recorded as an entry. A train placed while
  Record was off is added once Record is on again and it is still on the
  layout ([#1370](https://github.com/rails49/control/issues/1370)).

A new entry goes after the last entry at or before its time. An entry that
is `out` follows its request: `ended` with the clock's time at
`request_completed`, `rejected` at `request_rejected`, `cancelled` at
`request_cancelled`. A cancel leaves the entry in the document. With Record
off, or before the timetable has started, a drag is a request with no
entry. `tc49/schedule/timetable_record_wanted`
switches Record. A placement, a removal or a move of a train already in
`trains` leaves its line as it was. Reordering of the request list adds
nothing, and a placement adds the train to `trains` and nothing else.

A person changes the loaded timetable with three gestures
([#1354](https://github.com/rails49/control/issues/1354),
[#1368](https://github.com/rails49/control/issues/1368)):

- `tc49/schedule/entry_wanted` changes one entry, or deletes it. Entries
  carry no id, so the gesture names the entry as it reads now, and the
  scheduler changes the first entry equal to it. Where none is equal the
  gesture is dropped. A changed time moves the entry to its place in the
  order, after the last entry at or before the new time. The entry keeps its
  round, its state, its request and its ending. Changing or deleting an entry that has
  gone out changes the timetable and leaves the request alone. The gesture
  is taken in every phase, with Record on or off and at any power value, so
  an entry that ran tonight can be changed for the next run.
- `tc49/schedule/timetable_rename_wanted` renames it. The scheduler writes
  the document under the new name, then deletes the one under the old name.
  It is dropped where the store has a timetable of the new name. Renaming
  `untitled` keeps it from being replaced by the next recording.
- `tc49/schedule/timetable_repeat_wanted` sets its `repeat`, so a
  three-hour sequence can repeat every three hours. It is taken only while
  power reads `off`, so a round in progress does not change under the
  trains, and is dropped where an entry would fall at or after the start
  plus the new repeat. In `running`, every entry moves by the same number
  of rounds: the clock's round under the new repeat less its round under
  the old one. Where that would put an entry below round 0, the lowest
  entry goes to round 0 and the others move as far. So each entry keeps its
  place relative to the clock's round, and a train a round late stays a
  round late. An entry's state, request and ending stay. In `starting`
  after a load the rounds stay.

The scheduler writes the document to the store at each change to it, on a
thread of its own and in order, so a write to a store that does not answer
holds up no gesture. A load, a rename and a restart read the store on the
loop's thread, after the writes asked for before them, and wait for its
answer: until the store answers, the scheduler takes no gesture and releases
no entry. A change of an entry's state alone is no change to the document. It
is the one writer of a loaded timetable: a hand edit of that file is lost at
the next write. It publishes the loaded timetable on
`tc49/schedule/state/timetable` when it changes.

After a restart it adopts that row as it adopts facing, and reads the
document from the store. Where the two differ the row's entries are kept. A
row it cannot read, or a name the store has no document for, leaves no
timetable loaded. A request can end while the scheduler is down, so an entry
that is `out` whose request the first allocation row does not list becomes
`ended`. Loading another railroad leaves no timetable loaded. A rebuild
under the same railroad name keeps the loaded one, as it keeps facing
([ADR-0071](adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)),
and the fast clock keeps its time, day included, so the entries not yet
out are due as they were before it
([#1372](https://github.com/rails49/control/issues/1372)). After a restart of
`layout` or the simulator the clock starts on day 0, and an entry in a later
round waits until the clock reaches that round.

It **loads** a timetable and **releases** its entries on the fast clock
([#1353](https://github.com/rails49/control/issues/1353)).

- **Load.** `tc49/schedule/timetable_wanted` without `new` loads the
  timetable of that name from the store, in place of the one loaded. It is
  taken while power reads `off` and once an allocation row was read. A
  name the store has no document for, and a document that does not read,
  leave what was loaded. The phase is `starting` and Record is off. A load
  cancels no request.
- **To the start blocks.** The app never places a train, so the start is
  reached by driving. A train's start block is the block and facing the
  row's `stop.trains` gives it where the row has `stop`, and the one the
  timetable's `trains` gives it otherwise. A train `stop.trains` does not
  name has none while the row has `stop`
  ([#1674](https://github.com/rails49/control/issues/1674)). After a load,
  and after a person starts a stopped timetable, for each train that has a
  start block and stands in another block, the scheduler submits one
  request there, composed as a drag is. Its `dest` is the one arrival end
  that leaves a train run in nose-first facing as its start block says:
  `<block>.A` for `A-to-B` and `<block>.B` for `B-to-A`. Where the
  dispatcher rejects that as `unreachable`, the scheduler submits a second
  to both ends of the block. Where it rejects that as `unreachable` too,
  the scheduler turns the train, as Turn around turns it, and submits a
  third to both ends of the block: the train leaves with its other end
  leading. The facing row of the turn goes out
  before the third `request_submitted`. Where the turn is dropped, because
  the train has a request in flight or a granted move not yet taken up,
  no third is submitted. Where the third is rejected as `unreachable`, the
  scheduler turns the train back and submits nothing more. A request
  rejected for another reason, or cancelled, is followed by nothing. The
  second and the third are listed in `positioning` before the one
  rejected ends, so the timetable does not start between the two. None of
  these turns adds an entry, whatever Record reads
  ([#1675](https://github.com/rails49/control/issues/1675)). A train that
  backed into its start block is turned again there, by **Facing as
  recorded** below. A train standing nose to the buffer of a
  terminal block is turned when its move out is granted, and arrives
  nose-first too. A train in its start block, whatever its facing, a train
  off the layout and a train with no start block get none.
  These requests wait in the dispatcher's list until power is on, as any
  request does. They are not entries, and the row lists their ids in
  `positioning` until each ends.
- **Facing as recorded.** A train that stands in its start block facing
  the other run than its start block's facing is turned by the
  scheduler, as Turn around turns it: one facing row changes its facing
  and its leading end. A train with a request in flight, or a granted
  move not yet taken up, is not. This is asked at three times: after the
  row that first says `starting`; when a request listed in
  `positioning` ends, however it ended; and when the timetable starts,
  before any entry is released. At no other time, so a train a person
  turns after the load stays turned until the start. The turn adds no
  entry, whatever Record reads. Its entries then depart by the recorded
  end ([#1517](https://github.com/rails49/control/issues/1517)).
- **Start.** The timetable starts by itself when power reads `on`, the last
  of them has ended, however it ended, and each train that has a start
  block and is on the layout stands in it, whichever way it faces.
  A train stands in the block the allocation row names for it, and a train
  the row's `crossing` names stands in no block. A train off the layout is
  not waited for. So a train whose request was rejected or cancelled holds
  the start until a person drags or places it there. The timetable also
  starts when a person asks on `tc49/schedule/timetable_start_wanted`,
  whatever power reads and wherever its trains stand. The scheduler publishes
  `tc49/layout/clock_wanted` with the start time on day 0, or with `stop.at`
  after a stop, and the phase is `running`. The row that reads `running`
  goes out before the frames of any entry released then
  ([#1670](https://github.com/rails49/control/issues/1670)). The binding
  keeps that time as the railroad's clock start.
  After a start, a row said before the clock took that time can still
  arrive. Rows are passed over until one reads from that time to two
  beats past it, twice the speed-up in seconds.
- **Time.** A clock row's time is the clock's, fast-clock seconds since
  midnight of day 0 with no upper limit, and an entry's `at` is on the same
  scale. So an entry at `1d01:00` is due on day 1, not at 01:00 on day 0.
- **Rounds** ([#1367](https://github.com/rails49/control/issues/1367)). A
  timetable repeats every `repeat` and never ends. In round _n_ an entry is
  due at its `at` plus _n_ × repeat. An entry that has ended, been
  rejected, cancelled or skipped moves to the next round, `later`, once the
  clock reaches the start of that round, the start plus (_n_ + 1) × repeat.
  One that is not done stays in its round until it is, and moves at once if
  the next round has begun. A train still late when the next round begins
  runs late into it, and nothing is dropped. The row gives each entry's
  `round`.
- **Set forward, set back.** A clock set forward makes the entries passed
  over due, in order. A clock set back makes the entries not yet out
  `later` again. No entry moves back a round, so nothing is released twice.
- **Release.** A train's entries go in order, round after round: each
  after every entry of its train before it in (round, position) order has
  ended, been rejected, cancelled or skipped, so its first entry of a round
  waits for its last of the round before. Each waits for the dwell of the
  train's entry before it where that one ended by arrival. The dwell runs
  on the clock from the arrival, across midnight too. An entry with `to` is composed as a drag of
  its train to those arrival ends, so it has a drag's id and departure end,
  a bare block goes out as both of its ends, and it chains after the
  train's latest request in flight, a person's included. A turn-round is
  the reversal a person's gesture makes, and
  waits while its train has a request in flight. An entry for a train off
  the layout is `skipped` in that round only, and runs in the next round
  once the train is placed. A rejected or cancelled entry is not released
  again in its round.
- A person's own drag during a run is composed at once, whatever dwell an
  entry stated. With Record off, as a load leaves it, it adds no entry.
- The timetable stays loaded until another is loaded or made.
- **Stop** ([#1673](https://github.com/rails49/control/issues/1673)). A
  person stops a `running` timetable on
  `tc49/schedule/timetable_stop_wanted`. It is dropped in any other phase,
  with none loaded, and after a restart until the first clock row and the
  first allocation row
  ([#1670](https://github.com/rails49/control/issues/1670)). The phase is
  `stopped`, and the row's `stop.at` is the clock's time rounded down to
  the minute. `stop.trains` names each train the timetable names that is
  on the layout and has no request in flight, in the block the allocation
  row names and the facing the scheduler holds. A train with requests in
  flight, whoever submitted them, is named when the last of them ends,
  however it ended, in the block and facing it then has. A request
  submitted after the stop does not hold it back. At `request_completed`
  the facing names the block the request ended in, also on a railroad run
  without sensors, where the allocation row names that block only later.
  A train off the layout is left out. Nothing is cancelled and nothing is
  written to the store: an entry that is `out` follows its request. A
  request to a start block still out after a load leaves `positioning` and
  stays in flight, and nothing follows its ending: no turn, and no further
  request after an `unreachable` rejection
  ([#1670](https://github.com/rails49/control/issues/1670)).
- **While stopped** no entry is released and no turn-round entry is
  applied. A clock row changes nothing of the timetable: no entry becomes
  due and none moves to the next round. An entry that ends by arrival has
  `stop.at` as its ending, so its train's dwell runs from where the
  timetable goes on. A drag is a request with no entry and a turn-round
  adds none, whatever Record reads, and no train is added to `trains`.
  Record, an entry change and a rename are taken as in `running`. The
  repeat is taken with power `off`, and the rounds move as in `running`
  with `stop.at` read in place of the clock. A load or a new timetable,
  with power `off`, replaces it, and the row then has no `stop`. Power `on`
  changes nothing: the timetable stays `stopped`.
- **Start after a stop**
  ([#1674](https://github.com/rails49/control/issues/1674)). A person
  starts a `stopped` timetable on `tc49/schedule/timetable_start_wanted`,
  taken once an allocation row was read. The phase is `starting`, `stop`
  stays in the row, and each train is sent to its start block, the block
  it stood in at the stop, as after a load. What holds while stopped holds
  until the timetable goes on, as **Start** above has it. When it goes on,
  the clock is set to `stop.at`, every entry keeps its round, state,
  request and ending, and `stop` leaves the row. So an entry five minutes
  away at the stop is five minutes away, and a train that arrived in the
  break stands its dwell from where the timetable goes on. A train
  `stop.trains` did not yet name is not added. A request to a start block
  still out leaves `positioning` and stays in flight, and nothing follows
  its ending: no turn, and no further request after an `unreachable`
  rejection. After a load such a request stays listed and is followed as
  above.
- **A restart** adopts the phase, `stop`, the row's `positioning` and each
  entry's round and state. An id the first allocation row does not list
  has ended. A `running` timetable takes the clock's time from the first
  clock row and goes on. A `stopped` one stays stopped, a `starting` one
  waits as it did, and a train `stop.trains` did not yet name is not
  added. A request to a start block rejected as `unreachable` after a
  restart gets no turn and no further request.

The rule and its state are `src/tc49/scheduler/release.py`, which has no
bus. `scheduler.py` tells it what the bus said. A scheduler given no store
client, as by the test harness and the bench, makes and loads no timetable
and publishes no timetable row.

### Dispatcher

*Reads* the layout and the railroad's **roster**: train lengths for the
admission fit check, made only while `tc49/layout/state/settings` says
`short_blocks` is `false`, and the whole of what makes a train **known**
([ADR-0039](adr/0039-a-train-may-be-off-the-layout.md)).

A run is built from a railroad, and nothing in a railroad places its trains
(#171), so a run an operator drives comes up with an **empty layout** and each
train arrives on a person's `placement_wanted`; the harness's batch loop,
built from a scenario file, stands its trains from the document instead. The
roster cannot come off the bus.
Sensors are anonymous, so the lock table the dispatcher recovers identity from
has to be seeded before the first sensor event, and `request_submitted`
carries no length.

Where a **`state/allocation` value survived a restart** the placement comes
from it instead. Its `trains`, `crossing` and `occupied` are adopted before the
standing locks are published: `occupied` per train and per entry, only for a train
that kept its restored position and only an entry this railroad has and no other
train has taken, with the train's own block appended if absent. Each entry is locked
and published with the standing locks, a value with no `occupied` is a cold
start, as one with no `trains` is, and what is on a list stays occupied until the train's next move or a placement
([#1171](https://github.com/rails49/control/issues/1171)). Lengths still come from
the roster and are not judged: a train the value stands in a block shorter
than it comes up there, as a placement would stand it
([#1597](https://github.com/rails49/control/issues/1597)). `locks` and
`requests` are not adopted at all, so what a train holds
ahead is not rebuilt, no move is followed, and the queue comes back empty.
Each request the value lists is cancelled `revoked`, in the list's order,
so whoever submitted it stops waiting on it; one submitted while the
dispatcher was down was never listed and is not
([#1528](https://github.com/rails49/control/issues/1528)).

That value is **read** like any other payload: rule 4 does not exempt the
moment a retained one is read, and a value that states no picture at all
leaves the dispatcher starting as a cold start does — every train on its
document placement — rather than refusing to start. It is read a train at a
time, so a picture naming one train unreadably loses that train and keeps the
rest, exactly as a picture the document overrules does.

Placement is decided **one train at a time**. A train the picture does not
name starts where the document says. Where that is a block the picture already
stands another train in, the contested block goes to the train with nowhere
else to stand. The other falls back to its own starting block. Where that is
taken too, it comes up placed nowhere at all and is shown as a train with no
block ([ADR-0039](adr/0039-a-train-may-be-off-the-layout.md)).

*Subscribes* `tc49/layout/#` and `tc49/dispatch/#` — the request and the five
gestures it responds to (`placement_wanted`, `cancel_wanted`,
`arrival_wanted`, `reorder_wanted` and `point_wanted`) sit under its own name, its own announcements come
back past it ignored, and the two commands on the layout filter pass by
unread. The layout filter carries `tc49/layout/state/unknown_sensors`,
`tc49/layout/state/overdue`, `tc49/layout/state/taken`,
`tc49/layout/state/set` and `tc49/layout/state/settings`, each read as the
power is: on starting, from the value the bus holds, and by its stamp. An
aspect counts only through the transits `state/set` lists, a move is granted
only over one, and a change to the row sweeps; no row means none is set
([#1425](https://github.com/rails49/control/issues/1425),
[DISPATCH.md](dispatcher/DISPATCH.md#aspects)). Of the
settings it reads `short_blocks` and `without_sensors`. While `short_blocks` is
`true` a route may end in or pass through a block shorter than the train and
admission prunes nothing as `no_fit`
([#1287](https://github.com/rails49/control/issues/1287)). While
`without_sensors` is `true` readings are ignored, and a launch locks the whole
route and publishes `route_chosen`, one `lock_granted`, one
`tc49/layout/align` per transit of the route in route order, none for a transit
that conflicts with an earlier one of the route, and no `move_granted`: the run ends by "arrived" (`arrival_wanted`), a cancel, a
placement or a removal
([#1319](https://github.com/rails49/control/issues/1319),
[DISPATCH.md](dispatcher/DISPATCH.md#without-sensors)). Until a row is heard
each is `false`, and a railroad load starts them so again.
*Publishes* the eleven `tc49/dispatch/*` events, plus `state/moving`,
`state/aspects`, `state/disputed`, `state/unfit`, `state/broken` and `state/allocation`. The last of those is
its picture of the run, written out from the lock table whenever it changes,
so a client that joins an idle railroad has something to draw
([ADR-0032](adr/0032-a-joining-client-is-served-the-runs-retained-state.md)).
On the layout filter it publishes `tc49/layout/align`, one for each transit
it locks to a train, at the lock. A transit that conflicts with an earlier
transit of the same route that the train still holds gets its `align` when
the train releases the last such transit
([#1430](https://github.com/rails49/control/issues/1430)). A move granted
again after `layout` took it back gets an `align` of its own
([BUS.md](../../bus/docs/BUS.md#layout), `tc49/layout/align`). Right after each
`move_granted` at `caution` or `clear` it publishes `tc49/layout/move`,
the grant's train and block with its transit split into `connection` and
`transit`, and no speed; a grant at `stop` gets none
([#1664](https://github.com/rails49/control/issues/1664)). The `move` says in
`last` whether that block is the last of the request's route. `layout` ends
a move in a centered stop only where it is, and a train whose route goes on
runs to the far sensor of every block
([#1681](https://github.com/rails49/control/issues/1681)).

**It routes only while power reads `on`**
([ADR-0078](adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
`layout` owns the switch and states it on `tc49/layout/state/power`, and the
dispatcher reads it there and nowhere else. It reads the value the bus already
holds when it starts, and with none it takes the railroad for `off`, which is
where the railroad comes up. While power reads `draining` or `off` the
dispatcher **commits nothing**: a sensor still applies where it lands, and the
sweep's grant pass is what stops, so no route is chosen, no move granted and
no lock taken, while admission goes on accepting and queuing. A move already
granted still runs to its sensors and releases its locks, since nothing on the
bus retracts a `move` already sent, and a train under way takes no next move:
a drain stops it in the block it is entering, with its route and its locks.
Every signalled end shows `stop` while power is not `on`. Power reading `on`
again runs a sweep, so the press itself routes, and every train carries on
with what it was granted (ADR-0047).

**`state/moving` says whether anything would be stranded**: true while any
train is crossing, so cutting the supply now would strand it. It is a boolean
beside power rather than a value of it — a drain is moving while a granted
move runs to its sensor, and not once the train stands in the block it
entered, though it keeps its route and its locks
([#844](https://github.com/rails49/control/issues/844)). A crossing whose entry
and far sensors are both listed does not count where no throttle holds the
train, because `layout` has stopped it and a person's off press has to be able
to finish its drain; one with only one of them listed does
([#1152](https://github.com/rails49/control/issues/1152),
[#1171](https://github.com/rails49/control/issues/1171)). A train
`state/taken` names counts with both listed: `layout` leaves it running under
its throttle, and the drain waits until the person lets it go or presses the
stop sign ([#1187](https://github.com/rails49/control/issues/1187)). Nor does a train on
`state/overdue`: `layout` has stopped it for not arriving within its allowance,
and it stands until it arrives, a throttle takes it, or it is placed or removed
([#1191](https://github.com/rails49/control/issues/1191)).
`layout` reads it to end a drain by switching the supply off
([ADR-0062](adr/0062-track-power-is-cut-only-when-nothing-is-moving-and-the-layout-checks.md)).
The dispatcher publishes it from its constructor, so a client that joins is
served a value, and again whenever it changes; a value that changes nothing
publishes nothing.

**A block with an unknown sensor is out of use**
([#1152](https://github.com/rails49/control/issues/1152), [DISPATCH.md](dispatcher/DISPATCH.md#out-of-use)): while either of
its sensors is on `state/unknown_sensors` nothing is granted into it, out of it
or through it, and the rest of the railroad runs. A route round it is found. A
request with none waits, refused `held` and not rejected. A train already on a
route through it keeps that route and its locks and waits at its signal, and a
signal over a move into it shows `stop`. A placement on it is accepted. The list
changing sweeps, so a sensor returning routes at once with no press; a row that
changes nothing sweeps nothing, and an unreadable one is dropped.

**It alone reads `tc49/dispatch/placement_wanted`**, a person saying where a train
actually is. Only the dispatcher knows whether a block is free, so a second
reader would have to agree with it on every precondition. The train has to be
known either way, and either direction is accepted **at any power**
([#821](https://github.com/rails49/control/issues/821),
[ADR-0069](adr/0069-a-train-comes-off-while-running-and-its-track-opens-when-it-reads-clear.md)).
A gesture that fails a precondition is dropped without an answer, and is in
the trace. A request in flight was a third and is not one any more: the
placement **cancels** it first
([ADR-0049](adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)),
so `request_cancelled` precedes `train_placed` or `train_removed` and both of
those always describe a train with no request. The reason says which direction
the gesture pointed — `displaced` into a block, `removed` off the layout. The
block is judged before the cancellation, as the cancellation would leave the
railroad, so a placement that is refused changes nothing: the requests stand,
and so does a move in progress
([#1062](https://github.com/rails49/control/issues/1062)).

A placement **does not defer** where a move is outstanding, as a
`cancel_wanted` does: the person is answering the move the sensors may never
answer, so the request retires at the gesture. A sensor that arrives for it
afterwards explains nothing and is named on `state/disputed`
([#1154](https://github.com/rails49/control/issues/1154)), which is what a detector firing under a train somebody has moved by
hand should do.

Naming a **block** puts the train there. The block has to exist, fit the
train, and be free of every claim: no lock on it, and not on a committed
route, which under `Incremental` are not the same set. That is what makes a
placement safe while the dispatcher routes: no grant is about to send a train
into a free block. Where the train stands
now is not a precondition at all. A train adopted with no placement is exactly
the one a person has to say something about, and it has no standing lock to
move, only one to take. Having accepted, the dispatcher moves the train's
standing lock and publishes `train_placed`. The scheduler reads that to carry
facing into the new block, and the layout interface to move the train under
it.

Naming **`block: null`** takes the train off the layout
([ADR-0039](adr/0039-a-train-may-be-off-the-layout.md)). It is one gesture
that works in both directions, because putting a locomotive on the track and
lifting it off are the same act with a different destination. The train leaves
`block_of` and `train_removed` says so. What it held is released as one
`lock_released`, except each block a detector last read occupied: that stays
held by the train until it reads clear, and the transit it was crossing stays
until both its blocks have opened. That clear reading is explained and releases
the block. The removed train may be put back into a
block it still holds; any other train is refused there. The scheduler drops its facing on it and the layout
interface forgets it.

This is not deletion: the train stays on the roster and can be placed again. A
train with a request in flight **is** lifted off, its request cancelled
`removed` on the way, so a derailment partway through a route ends with the
locomotive in a person's hand rather than with the power turned on and the
train run on to a destination it is no longer heading for. The key is read for
**presence**: an explicit `null` says nowhere, and a frame that has lost the
field is refused rather than read as a `null`.

**It alone reads `tc49/dispatch/cancel_wanted`**, a person ending one
request without it arriving
([ADR-0049](adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)),
and **`tc49/dispatch/reorder_wanted`**, a person moving one in the list it
serves
([ADR-0080](adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
Both name a request by its id. A cancel ends that request and the train's
requests chained after it, and an id the dispatcher does not hold is dropped
like any other gesture it cannot act on. It is accepted **at any power**:
cancelling ends one request, and turning the whole railroad off to do it
would stop every other train to let one go.

What a cancelled request held is released, **all of it but the block the train
stands in** — under `FullRoute` that is the whole route, every transit and
every block beyond the origin — as one `lock_released`, and the sweep that
follows hands it to whoever was waiting on it. The one thing a cancellation
cannot do on its own word is take a move back: a turnout usually has no
detector, and a train stopped halfway across the points reads like one that
never left. So where one is outstanding the request is marked, granted
nothing further, and `layout` is asked for the move back on
`tc49/layout/withdraw_wanted`, naming the train, the transit and the block
the move enters. `layout`, which writes every speed a train is
given, takes it back where the train is still in its block: where nothing has
driven the train since the move was acted on, and where the train runs through
a block `layout` brought it into with its head short of that block's far
sensor, at which it then stops
([#1495](https://github.com/rails49/control/issues/1495)). A move held for
its train's arrival and asked back while the train runs is answered at the
far sensor, where the train stops and the move never starts (#1176).
[BUS.md](../../bus/docs/BUS.md#layout), `withdraw_wanted`, has each case. It says so on
`tc49/layout/move_withdrawn`; the request then retires as `request_cancelled`
at once, keeping the block the train is still in. A cancel with the head in asks nothing, and with its newest move ended it
retires at once. Otherwise it retires when that move's entry sensor clears or its
far sensor reads occupied, keeping what the train is on and giving up what it holds
ahead
([#1068](https://github.com/rails49/control/issues/1068),
[#1076](https://github.com/rails49/control/issues/1076),
[#1080](https://github.com/rails49/control/issues/1080)). A cancelled id
stays used for the session; no id ever resumes
([ADR-0033](adr/0033-a-request-id-is-unique-not-meaningful.md)).

**It alone reads `tc49/dispatch/arrival_wanted`**, a person saying the train
of an underway request is in its destination block, on a railroad run without
sensors, where nothing else says so
([#1320](https://github.com/rails49/control/issues/1320)). It is accepted at
any power while `without_sensors` is `true`; anything else is dropped like
any other gesture it cannot act on. Everything the train holds but the
route's last block is released as one `lock_released`, `request_completed`
follows, then `train_placed` naming the train and that block, which the
scheduler and the layout interface read as for a placement. A request chained
after it departs from there at the sweep that follows.

**At every power value it publishes what the detectors dispute**
([#1154](https://github.com/rails49/control/issues/1154)), on `state/disputed`:
the blocks with a sensor whose `occupied` reading no train explained when it
came ([#1164](https://github.com/rails49/control/issues/1164),
[#1492](https://github.com/rails49/control/issues/1492)). What explains a
reading is in [GOALS.md](GOALS.md#what-the-app-is-assumed-to-be-told). At power-up
every detector reports at once and anonymously, which is the moment a restored
placement is least trustworthy. Naming the blocks means a person checks a
handful rather than walking the whole railroad.

**A clear reading disputes nothing.** A short train stands between its block's
two sensors and both read clear, so it is granted as any other. A block is released
from under a train only by its exit sensor reading occupied then clear with the
train's head in the next block, or by a later move's entry sensor clearing
([#1171](https://github.com/rails49/control/issues/1171),
[GOALS.md](GOALS.md#dispatching)).

The set **resolves nothing**, because no sensor says *which* train it saw. A
person ends each entry with a `placement_wanted`, or the block's sensors read clear, and
the set empties as they do. Only blocks the layout has actually reported on take part. **Silence is
not a clear reading**, so a binding that reports no occupancy at all disputes
nothing rather than disputing the whole railroad. Turning the power on with
entries outstanding is allowed, and the set stands. A disputed block is not
entered until it reads clear, by the train holding its lock either
([ADR-0077](adr/0077-a-train-is-not-sent-into-a-block-that-reads-occupied-and-a-move-ends-on-both-readings.md)):
that train's refusal names holder `""`, since what stands there is nobody's
train, and its signal shows `stop`. A train that occupies a disputed block is
granted no move out of it, and is refused the same way
([#1496](https://github.com/rails49/control/issues/1496)). The others run
([#153](https://github.com/rails49/control/issues/153), [#1164](https://github.com/rails49/control/issues/1164)).

It is also the **only component that checks a payload**. A browser can publish
anything at all, nothing standing between it and the broker, so the dispatcher
never raises on a bus payload. A request
naming a train or a block that does not exist is answered `unknown_train` or
`unknown_block`. One naming a train that is on the roster but stands on no
block is answered `no_origin`, off the layout being a place a train can be
([ADR-0039](adr/0039-a-train-may-be-off-the-layout.md)). One that carries a
readable id but is otherwise not a request is answered `malformed`. One with
no readable id is dropped, there being nothing to address an answer to, and it
is in the trace already because it was published
([ADR-0034](adr/0034-the-bridge-enforces-the-topic-the-dispatcher-the-payload.md)).

The rule covers what the **layout** publishes too, for a second reason. No
page writes those topics, but the binding is another process on the broker,
and a bug in it must not take the dispatcher down.
The two observations fail in opposite directions. A `state/power` payload that
cannot be read counts as `off` ([Track power](#track-power)). A settled row that cannot be read is dropped: it is a reading
nobody made, so the last value stands, and silence is not a clear reading
([#181](https://github.com/rails49/control/issues/181)).

The dispatcher's semantics are [DISPATCH.md](dispatcher/DISPATCH.md) and
[SAFETY.md](dispatcher/SAFETY.md); its internals are
[dispatcher/INTERNALS.md](dispatcher/INTERNALS.md).

At this boundary it is **entirely asynchronous**. Requests arrive as events,
and everything that happens to a request is announced as an event:
`request_admitted`, `request_rejected` (at admission, or at the first attempt
to launch), `request_completed`, `request_cancelled`. The request id is what
ties the events
together and what identifies a duplicate, which is dropped. A request stating
a departure block its train is not standing in gets one of those answers,
`wrong_origin`, rather than raising, because the submitter may be a browser
([ADR-0021](adr/0021-a-bad-request-is-answered-not-raised.md)).

Sensor readings are **applied where they land** (ADR-0047). The dispatcher reads
`tc49/layout/state/settled/sensor/<block>.<end>`, and a reading that re-asserts the
level it already holds is an at-least-once repeat and a no-op. A change is taken
against every move that expects that sensor, as the reading table in
[GOALS.md](GOALS.md#dispatching) says
([#1171](https://github.com/rails49/control/issues/1171)). What it releases goes out
as `lock_released`, a head in a block brings the aspects and the allocation up
to date before any grant that follows, and the reading that ends a request's last move ends
the request. Every changed reading ends in a **sweep** over the whole waiting set, as does
anything else that changes the lock table or the waiting set: a request admitted, the
power reading `on` again, the list of unknown sensors changing. Every grant is `safe()`-checked
before it commits, so arrival order picks among safe options and never
reaches an unsafe state; under MQTT a sensor that arrives late delays a grant
rather than producing a wrong one. After a failure leaves a train unable to
finish, only that train and those needing its blocks wait
([SAFETY.md](dispatcher/SAFETY.md#why-it-is-deadlock-free)).

The aspect of every signalled block end goes on the `state/aspects` state
topic, republished whenever any of them changes. Signal heads, the panel and a
person driving by eye all read it, not only `layout`, and a
subscriber that connects late needs the whole picture rather than the next
change
([ADR-0025](adr/0025-a-signal-is-what-the-dispatcher-tells-the-driver.md)). An
end nothing ever leaves carries no signal and does not appear.

Each granted move is published as its own `move_granted` event, separate from
the `lock_granted` record: the grant is what the `move` follows, and the record
of locks feeds the utilization metric. A `FullRoute` launch locks a whole
route in one grant while granting one move. At startup the dispatcher
publishes a `lock_granted` for the standing lock of every train its lock table
came up seeded with, because the trace has to carry the initial occupancy or
the utilization metric cannot see idle trains.

### Curves

*Reads* `GET /decoders`, the roster and the decoder make files shipped with
control at each build. *Writes* `POST /decoders/<addr>/measurements` and
`PUT /decoders/<addr>`. *Subscribes* `tc49/layout/pass_timed`,
`tc49/layout/state/settings`, `tc49/curves/decoder_wanted` and
`tc49/layout/cv_answered`. *Publishes* `tc49/curves/state/curve/<addr>`,
`tc49/curves/state/makes`, `tc49/curves/state/setup/<addr>` and
`tc49/layout/cv_wanted`.

`curves` follows the railroad row and publishes, at each build, the speed
curve of each locomotive on the roster that has an address, fitted from the
decoder's record (GLOSSARY.md, **Speed curve**). The row also says
`estimated`, the top speed of the points fitted to the passes made since
control last wrote the decoder's top-speed CV, or to all its passes where
control has not set the decoder, and leaves it out where there is no such
pass. The rest of the row is fitted from all the passes. At each build the
app also publishes `state/makes`: the decoder makes control ships
(GLOSSARY.md, **Decoder make**), each with its name and the CV writes refused
for a decoder of that make. Each `pass_timed` becomes a
measurement: the magnitude and direction of the fraction written, the speed
in mm/s, the block, the end entered by, the seconds and the length, and the
train's cars. It is added to the decoder's record in the store, which keeps
the newest in each bin of fraction
([LAYOUT.md](store/LAYOUT.md#decoder-schema)), and the row for that address
is fitted again from the record the store answers and published. The
write is made on the loop's thread and waited for, so a store that does not
answer holds the passes on the bus in order. A write the store refuses is
logged and publishes nothing. A curve with no measurements is the assumed
top speed in km/h at the installation's scale, so a `state/settings` saying
another scale publishes every row again. Before each build the app waits for
the broker to hand over `state/settings`, so its first rows are at the
installation's scale, and at N where the broker holds no such row. At every
rebuild the app clears its
rows before the next build publishes them.

**Decoder setup** (GLOSSARY.md, **Decoder setup**;
[rails49/.github#116](https://github.com/rails49/.github/issues/116)). A
`tc49/curves/decoder_wanted` starts an action on the decoder at one address,
and `tc49/curves/state/setup/<addr>` says how it stands: `running`, then
`done` or `failed` with the step it ended at. `curves` runs one action at a
time. It drops a request that arrives while one runs, and one for an address
that is not a locomotive car of the railroad. It asks one CV at a time
through `tc49/layout/cv_wanted`, as the stock view does, and waits for the
answer on `tc49/layout/cv_answered`. An answer that says `failed`, or none
within 15 s, ends the action and leaves the decoder's record as it was.
`setup` is on the programming track. It reads the decoder's address and
fails where it is not the car's. It takes the make the request names, or
recognises it from CV 8, CV 7 and each candidate's product CVs. It writes the
make's straight-through CVs, reads the start CV where the make has a mid CV,
and writes the top-speed CV at its highest value and the mid CV after it.
Then it writes the decoder's whole record: the make, the CVs written and the
start CV read, the time, and no measurements, since a pass made before says
nothing of the decoder as it is now. A pass timed while a setup runs is
dropped with them. `curves` publishes the curve row again and the `done` row
after it, so a page that reads the record at `done` reads the new one.
`adjust` is on the main, at the car's address. It fits the passes timed
since the top-speed CV was last written, and fails where there is none or
the decoder is not set up. From them it works out the value of the top-speed CV
that brings full throttle to 120% of the car's maximum speed, rounded up to
a multiple of 5 km/h (`throttle_maximum`, #1852), at the
installation's scale, within the range the decoder's make gives. Where that
is the value the record holds it writes nothing. Otherwise it writes the
top-speed CV and the mid CV that follows it, the mid CV first when the top
goes down, and then the record: the new CVs, the time, and every
measurement's fraction divided by the ratio the top speed changed by. A
measurement whose fraction is then above 1 is dropped, and the newest 5 in
each bin of fraction are kept. `layout` refuses a write on the main while
track power is not on or the locomotive moves, and the action then fails. The
setup rows are cleared as the app starts and at every rebuild, so a
`running` row left by a process that stopped does not stand. Under the
simulator nothing answers a CV request, and an action fails after 15 s.

### Layout interface

*Reads* the layout and the roster, and `/loaded` as it starts; *writes*
`/loaded` each time it is built on a railroad
([ADR-0072](adr/0072-the-railroad-is-loaded-from-a-settings-dialog-and-the-store-records-which.md)).
*Subscribes* `tc49/layout/align`, `tc49/layout/move`,
`tc49/layout/withdraw_wanted`, `tc49/layout/power_wanted`,
`tc49/dispatch/train_placed` / `train_removed`, `tc49/dispatch/state/aspects`,
`tc49/dispatch/state/moving`, `tc49/schedule/state/facing`,
`tc49/layout/sensor`, `tc49/layout/state/device/#` and `tc49/layout/cv_wanted`
(`layout` only). *Publishes* `state/railroad`,
`state/settled/sensor/<block>.<end>`, `move_withdrawn`, `state/power`,
`state/unknown_sensors`, `state/overdue`, `pass_timed`, `cv_asked` and
`cv_answered` (`layout` only) and the desired half of the device vocabulary
([BUS.md](../../bus/docs/BUS.md#device-vocabulary)).

That is the **role's** footprint, and its two bindings meet all of it. The
core app `layout` holds each sensor's level, settles it and passes it on
([layout/README.md](layout/README.md)); the simulator answers the
two commands and the two placement facts, publishes the sensors from delays of
its own
([ADR-0030](adr/0030-the-physical-railroad-is-the-normative-binding.md)), and
answers power commands as `layout` does ([Track power](#track-power)). It
answers no `withdraw_wanted`, driving every move at once, publishes no
`pass_timed`, ignoring speeds, and subscribes no `cv_wanted`: under the
simulator nothing answers a CV request, and its asker counts it failed after
15 s ([rails49/.github#116](https://github.com/rails49/.github/issues/116)).
A run has one of them.

The layout interface is where the system meets the track: **commands in,
observations out**, and it owns time. What it publishes is exactly what
hardware can produce: anonymous occupancy sensors and track power. It never
says which train it saw, because a detector cannot report that. The
dispatcher recovers identity from its own lock table, which is also the record
of which block is occupied: the interface keeps none. A train entering a block
trips its entry sensor with its head and its far sensor when its head reaches it, and
each reading goes out on `state/settled/sensor/<block>.<end>`. A train with no
further grant runs on and stops at the far sensor. A train `layout` drives
runs at its speed limit where its front is: short of the far sensor, the
block's passing speed, and past it the next block's passing speed, asked at
the entry sensor's first report and at each change of the far signal's
aspect ([#1659](https://github.com/rails49/control/issues/1659),
[docs/layout](layout/README.md#the-traction-write)). Where the far signal
shows `stop` it slows from the entry report to creep speed short of the far
sensor. A train that starts from standstill there, runs at or below the
block's stopping speed as it enters or as the far signal goes to `stop`, or
whose move ends in a centered stop there, runs at most at that stopping
speed, or at the block's passing speed where that is lower
([#1885](https://github.com/rails49/rails49/issues/1885),
[#1919](https://github.com/rails49/rails49/issues/1919)). A `move` that goes back
out by the end the train came in at is held until that stop.

**A sensor not reporting reads unknown**, from the start of `layout` until it
first reports a level and again after `sensor_silence` with no report or once it
reports `unknown`, and `state/unknown_sensors` lists it. `unknown` creates no
row, so the lock table stays correct: the level held stands. The train `layout` is driving into a block with both
sensors unknown stops, and carries on by itself when one returns and does not say
it has arrived, in `automatic` with the power on or draining. One unknown sensor
stops nothing: the far sensor stops the train, or with that one unknown the entry
sensor reading occupied then clear does. A train a throttle holds is never stopped
for this
([#1151](https://github.com/rails49/control/issues/1151),
[#1169](https://github.com/rails49/control/issues/1169)).

**A train that does not arrive stops.** A move `layout` drives that has not
arrived within the installation's arrival allowance, timed from the speed
`layout` last gave it, is listed on `state/overdue` and then told `0.0` where it
stands. Its route and locks stay held and its arrival still ends it; nothing
retries. A listed train is given no speed until it arrives, a throttle takes
it, or it is placed or removed, each of which takes it off the row. Time with
the supply off does not count, a train standing for both sensors unknown is
not timed, and neither a train a throttle holds nor a move `layout` never
drove, one granted in `manual` and not switched to `automatic` since, is ever
stopped for this. A switch to `manual` partway through a move leaves its clock
running
([ADR-0040](adr/0040-a-cross-expires-and-an-unfinished-one-stops-the-train.md),
[#1190](https://github.com/rails49/control/issues/1190)).

Commands name a **transit** rather than a piece of hardware. An `align` names
a connection and a transit, and carries the points that transit needs as
address-and-position pairs, so an adapter throws what it is told and holds no
table of its own. Those pairs come from the layout, derived from the addresses
in the drawing
([ADR-0031](adr/0031-the-layout-carries-the-points-a-transit-needs.md)),
rather than being kept by an adapter. A `move` carries no speed: the
interface works out the magnitude itself (the speed limit above) and gives it
a sign. Which way a train runs
along the track is the transit's near end composed with the train's facing,
its leading end and the way round each locomotive stands, and all are facts
this side of the boundary. The facing and the leading end are the scheduler's
state, one row, and the one thing the interface reads that is neither a
command nor a device row
([ADR-0052](adr/0052-layout-reads-facing-and-composes-the-sign-of-a-speed.md)).
A positive speed moves a train head first: the movement is head first where
it is nose-first and the leading end is `head`, or propelled and `rear`, and
a car runs its own forward where the movement is head first and it is
coupled `forward`, or rear first and coupled `reverse`. A `move` is signed
once, when it is acted on, and every step of its change of speed, each
change of its limit and its braking keep that sign whatever facing row arrives
later. A `move` for a train whose facing and leading end it has not seen is
held until they arrive, never guessed at
([ADR-0095](adr/0095-layout-holds-a-move-until-its-facing-names-the-block-the-train-departs.md)),
and a train whose cars carry no address is carried out with nothing to
publish.

One **obligation** comes with them: the layout interface must not act on a
`move` before the `align` that names the same transit. The two commands have
two publishers and the bus promises no ordering between topics, so nothing
upstream can guarantee the route is set before the train moves. Starting a
train onto points that have not thrown is a collision, so the duty has to sit
somewhere, and this is the only component that sees both commands.

How the obligation is met is the binding's own business: on the harness's
in-process bus the `align` is delivered first, and a hardware adapter pairs
them.

Where a point's address is reported, `layout` lists the transit on
`state/set` only once the point says it lies as the `align` asked, on
`device/point`, and stops the train if it says otherwise before the entry
sensor has read occupied then clear ([ADR-0097](adr/0097-a-reported-point-lies-where-device-point-says-and-a-train-waits-for-it.md),
[#1169](https://github.com/rails49/control/issues/1169)).

`layout` writes every point of an `align` each time, whether or not its
`wanted/point` row already holds the position asked
([#1136](https://github.com/rails49/control/issues/1136)): the row says what
`layout` last asked, not where the point lies, and a hand may have flipped it
since or its solenoid failed to fire on a drained CDU. Writing it again is the
only way to put it right, and the gap lets the CDU recharge, so a solenoid
fired where the point already lies costs a gap and nothing else. The points go
out in route order, each no sooner than one **point gap** after the last point
written by any `align`, a hand throw's included, so a later `align` waits
behind an earlier one's points. A transit is listed on `state/set` only once
a gap has passed since the last write that moved one of its points, and a
reported point says the position asked. `layout` does not hold the `move` for
any of this: the dispatcher sends it only once the transit is listed
([#1432](https://github.com/rails49/control/issues/1432)). Signals are not spaced. Time is the injected clock's, as the confirm time's and the clear hold's are.

`layout` says the railroad's settings on `state/settings` as each railroad is
loaded: the point gap, `short_blocks` and
`without_sensors`, the railroad's, and the
throttle silence, the sensor silence and the arrival allowance, the
installation's and the same whatever railroad is loaded
([#1130](https://github.com/rails49/control/issues/1130),
[#1149](https://github.com/rails49/control/issues/1149),
[#1188](https://github.com/rails49/control/issues/1188)). A person sets any
of them with `settings_wanted`, each field optional and the whole dropped
where any is out of range
([#1131](https://github.com/rails49/control/issues/1131)), taken at any
power and with no rebuild and said at once. The gap is used for the next
point written and the throttle silence from the next check of who has gone
silent, as is the sensor silence for who has gone unheard
([#1151](https://github.com/rails49/control/issues/1151)).
`short_blocks` is whether a route may end in or pass through a block shorter
than the train: `layout` keeps and says it and runs on nothing, a placement
keeping its length check whatever it says, and the dispatcher routes on it
([#1286](https://github.com/rails49/control/issues/1286),
[#1287](https://github.com/rails49/control/issues/1287)).
`without_sensors` is whether the railroad runs without sensors: `layout` and
the simulator keep and say it and run on nothing, acting on it being the
dispatcher's ([#1316](https://github.com/rails49/control/issues/1316),
[#1319](https://github.com/rails49/control/issues/1319)). The gap,
`short_blocks` and `without_sensors` are kept with the
railroad in `layouts/<layout>.settings.yaml`, the two silences and the
arrival allowance with the installation in `installation.yaml`, read once as
`layout` starts
([#1132](https://github.com/rails49/control/issues/1132),
[#1149](https://github.com/rails49/control/issues/1149),
[#1188](https://github.com/rails49/control/issues/1188)). The arrival allowance
holds from the next check of who is overdue
([#1190](https://github.com/rails49/control/issues/1190)). A
railroad that keeps none, or keeps one that does not read, is loaded at 0.5 s,
`short_blocks` `false` and `without_sensors`
`false`, an installation that keeps none at 5 s, 3 s and 60 s, and
nothing is written until a person sets it
([#1125](https://github.com/rails49/control/issues/1125),
[#1126](https://github.com/rails49/control/issues/1126),
[#1127](https://github.com/rails49/control/issues/1127)). The simulator says
and takes them by the same rule and keeps them in the same documents, so the
Settings dialog works on a simulated railroad; it runs on neither the gap nor
the silences ([#1140](https://github.com/rails49/control/issues/1140)).

A second obligation guards against a stale command: the layout interface
**acts on a `move` only if that train is standing at the transit's near end**
([ADR-0047](adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).
At-least-once delivery can repeat a `move` minutes late after a reconnect;
after arrival the train has left the near end, so the redelivery is a no-op
on state alone — no clock, no stamp, no agreement between apps. The same
check refuses a command overtaken by a hand's placement, and one naming a
train no longer on the layout.

Every payload the binding is handed is **read** and never trusted (rule 4):
the `move` it acts on, and the two placements it hears about below. A leaf
names the component that answers for it and not the process that published
this frame — the dispatcher publishes `move` today, and under MQTT it is
another container — so a binding that raised on one would be taken down by whoever
published it, leaving the railroad running with nothing watching it. A frame
that cannot be read is **dropped**: the interface reports observations and
answers nothing, so a refusal would have nowhere to go
([ADR-0034](adr/0034-the-bridge-enforces-the-topic-the-dispatcher-the-payload.md)),
and the frame is on the trace by virtue of having been published. A command the
layout contradicts is dropped the same way: one naming a transit this
railroad does not hold, **or** one whose transit reaches neither end of the
block the command says the train is entering. Either way there is no track
from anywhere over that transit into that block, so the command names no near
end for the train to be standing at, and the layout is the one thing that can
say so. This is one rule about reading a transit and a block that arrived
together, and it holds wherever the pair is read: the scheduler keeps it on
`move_granted` too, where a transit crossing neither end of the block entered
leaves no end to face the train away from. `align` is read by whatever acts on
it. The simulator throws no points, and reads an `align` only to list its
transit on `state/set` at once; one it cannot read is dropped
([#1425](https://github.com/rails49/control/issues/1425)).

**Who drives.** The railroad has one driving mode, `manual` or `automatic`,
and at most one throttle holds a train
([ADR-0079](adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)).
The gestures are this component's — `driving_wanted` switches the mode,
`take_wanted` takes a train for a throttle or releases it, `throttle_alive`
keeps a throttle's trains held, `throttle_wanted` is the throttle being
turned, and `function_wanted` switches one of the train's functions by name
([#849](https://github.com/rails49/control/issues/849)) — because the device row a throttle ends at has one writer and that
writer is `layout` (rule 1), while a throttle is any number of writers, two
tabs being two of them. `layout` comes up `manual` with no train taken, and
publishes `state/driving`, `state/taken` and `state/functions`, which is
where a view reads who is driving what and which functions are on. At each
build it writes off every function a model or a car marks `off`, for every car
with an address
([rails49/.github#116](https://github.com/rails49/.github/issues/116)). A second
take of a held train is dropped, and a throttle not heard for 5 s by default,
set per installation in `installation.yaml`
([DEPLOY.md](DEPLOY.md#a-silent-throttle)), has its trains released.

Within a granted move, a train no throttle holds is driven at its speed limit
in `automatic`, and it stands at its signal in `manual`. A train a
throttle holds is that throttle's to drive in either mode and at any time,
granted move or not
([ADR-0081](adr/0081-a-throttle-drives-outside-a-grant-and-a-release-keeps-its-speed.md)):
a lever is applied from the throttle holding the train while `state/power`
reads `on` or `draining`, and the first `occupied` report from the move's far
sensor writes `0.0`. A
train that was running there stands until the throttle sends `0`: until then
each nonzero lever frame writes `0.0`. A take, a release, a placement or a
removal of the train, and `state/power` reading `off`, end the wait without a
`0` ([#1421](https://github.com/rails49/control/issues/1421)). A lever
reversing a running train writes `0.0` until the throttle sends `0` or `layout` stops the train itself
([ADR-0084](adr/0084-a-reverser-moves-only-with-the-lever-at-0.md),
[ADR-0088](adr/0088-a-stop-the-layout-writes-frees-the-reverser-as-the-throttles-0-does.md)). Released
in `manual`, a train is written `0.0`. Released in `automatic` mid-move, it
keeps the speed the person left where that is at or below its speed limit and
is brought down to the limit where it is above, or is given its limit if it
stands
([ADR-0083](adr/0083-a-train-released-standing-mid-move-is-given-its-grants-speed.md),
[#1659](https://github.com/rails49/control/issues/1659));
with no move outstanding, or over dead rails, it is written `0.0`. Switching to `manual`, a train `layout` is
driving finishes its move and then stands; switching to `automatic`, each
train with a move outstanding and no throttle is given its speed limit.

Two things this does **not** change. The **dispatcher** still follows every
`move_granted` at `caution` or `clear` with a `move`, so the points still
throw and the transit is still armed; it never reads the mode.
It routes the same in both modes: every train holds its block
and may be granted, and every train moves only on a route the dispatcher
allocated. An operator running a signal at stop is rogue operation the system
does not model.

A `move` nobody is driving **still runs its course**: the points throw, the
near end is checked and the crossing is recorded, because that is the route and
the route is not the driving. The one thing that does not happen is the
traction write on the grant.

The UI's throttle view publishes the gestures
([ui/THROTTLE.md](ui/THROTTLE.md),
[#291](https://github.com/rails49/control/issues/291),
[#830](https://github.com/rails49/control/issues/830)) and the core app
`layout` acts on them
([#297](https://github.com/rails49/control/issues/297)), reaching a locomotive
through the same traction write a `move` does
([#296](https://github.com/rails49/control/issues/296)) — a lever states
nose-first, positive being the way the train faces, where a move states the
block it is going into, and the sign each decoder is given is composed the
same way from there, with the leading end held when each frame arrives.
They are not on the *Subscribes* line above because that is the **role's**
footprint and this is the physical binding's alone: the simulator has no
person's hand on it, every train it runs is driven on its grant, and a
railroad running under it publishes no `state/driving` or `state/taken` at all.

**A CV request** (GLOSSARY.md, **CV**) reaches a decoder through `layout`, as
every command to the hardware does
([ADR-0043](adr/0043-the-layout-interface-is-a-core-app-and-hardware-hangs-under-it-by-address.md)).
`layout` publishes a `tc49/layout/cv_wanted` it can read as
`tc49/layout/cv_asked`, with the same fields, for a translator to serve, and
keeps nothing about it. It answers `failed` on `tc49/layout/cv_answered`
itself, and passes nothing on, for a request on the programming track that
names an address, a read on the main, a write on the main with no address, a
write on the main while `state/power` does not read `on`, and a write on the
main to an address whose last `wanted/traction` is not `0.0`. An address it
has written no traction for counts as standing. A request it cannot read is
answered `failed` where its `id` reads and dropped where it does not
([ADR-0034](adr/0034-the-bridge-enforces-the-topic-the-dispatcher-the-payload.md)).
It is the one frame `layout` answers ([BUS.md](../../bus/docs/BUS.md#event-inventory),
[rails49/.github#116](https://github.com/rails49/.github/issues/116)).

On the physical railroad the layout interface is the core app `layout`, and
hardware sits under it by address, as thin translators speaking a device-level
vocabulary on the bus
([ADR-0043](adr/0043-the-layout-interface-is-a-core-app-and-hardware-hangs-under-it-by-address.md)),
which is the device vocabulary of [BUS.md](../../bus/docs/BUS.md#device-vocabulary).
The control loop that carries out a `move` — throttle up, watch the detector,
stop — stays private hardware configuration.

The **simulator** is a discrete-event engine: on an accepted
`move` it schedules what the sensors at the train's block ends would read on
steel, on two delays of its own, the transit delay and the clearing delay,
which a box sets ([DEPLOY.md](DEPLOY.md#what-the-box-declares), #1229), and it
owns pacing and termination — a batch run jumps the clock event to event and
stops when nothing is scheduled, nothing pending and no train rolling
([BENCHMARKS.md](bench/BENCHMARKS.md#termination)); live mode sleeps the same
spans and never terminates. That stop rule is the simulator's pacing rather than
part of the bus contract, and a hardware adapter never terminates at all.
For a move out through end `e`, into block Y through end `f`, started at `t`:
`e` reads occupied at `t`; `f` reads occupied at `t + transit`, when the train
stands in Y and takes its next `move`; `e` reads clear a clearing delay later;
and a clearing delay after that `f` reads clear and, where no later move of the
train has started, the far end of Y reads occupied. It publishes these on
`state/settled/sensor/<block>.<end>`, `layout`'s row, beside the two block
events
([#1170](https://github.com/rails49/control/issues/1170)), and it has no train
lengths and no notion of where a train is inside a block.
It says the fast clock as `layout` does, when it is given one, read off its
run clock once a second of it, and the clock is no event. A batch run
(`bench`) gives it none, so it publishes no clock and stops without waiting on
one
([ADR-0090](adr/0090-layout-publishes-the-fast-clock-and-the-railroad-keeps-its-start-and-speed-up.md)).
In both bindings the fast clock counts days from 0: a time is fast-clock
seconds since midnight of day 0, with no upper limit. A start of the binding
and a load of another railroad start it on day 0 at the railroad's start time.
A person's set saves its time of day, rounded down to the minute, as the start
([#1363](https://github.com/rails49/control/issues/1363)).
A rebuild under the same railroad name starts the new build's clock at the
time the last build's read, day included, at its speed-up. The old build hands
it to the new one as it hands over where the trains stand, and nothing more is
written to the store
([#1372](https://github.com/rails49/control/issues/1372)).
It stands while `tc49/layout/state/power` reads
`off` and runs while it reads `on` or `draining`. A railroad comes up `off`,
so its clock stands where it starts until power first reads `on`, and after
a break it runs on from the time it stood at. While it stands the row is
still said once a second with the same time, and a `clock_wanted` taken then
sets the time it stands at and the speed-up it runs at once it runs. The rule
is `lib/clock_row.py`'s, which reads the power row the binding states off the
bus, so `layout` and the simulator do not each write it
([#1350](https://github.com/rails49/control/issues/1350)).

A settled row says what a sensor read, and nothing of which train or block that
was. Initial occupancy is never published: the dispatcher's standing locks come
from its own placement.

**Track power** is the one observation that is not a sensor, and
`power_wanted` is the one command a binding checks against current state. Both
bindings answer it by one rule, kept in `tc49.lib.power`. The rule is
[Track power](#track-power); how `layout` carries it out is in
[layout/README.md](layout/README.md#power).

`train_placed` is the one thing besides a `move` that moves a train, and what
a binding does with it is its own business. The simulator stands in for a
train that would simply be where a hand left it, so it is told where the hand
put it. It is not a command, and nothing moves on it.

A reading no granted move accounts for **stops nothing but what it is about**
([#1154](https://github.com/rails49/control/issues/1154), in place of the drain of
[ADR-0048](adr/0048-an-unexplained-reading-holds-the-run.md)). The dispatcher
recovers train identity from its lock table, so a sensor reading occupied that no
train explains — a hand putting a locomotive down, a train driven out of its
block, a detector asserting on dirt — says the table has stopped describing the
steel there. The reading goes on `state/disputed`, a person is told, and a sweep
runs. A block with a sensor reading occupied is an obstacle no train is sent into, so it does
not rely on the rest of the railroad stopping. A clear reading under a train
that stands there says nothing, since a short train stands between its block's
sensors, and the train is granted as any other.
It guesses nothing: occupancy is anonymous, so there is no train to place. It
does not raise either, a payload never being a reason to leave the bus
(rule 4).

A lock table that has stopped agreeing with itself **drains the railroad**
([ADR-0076](adr/0076-a-broken-lock-table-holds-the-run.md)): that is a bug in the
software rather than a failure on the railroad. After every
event and before every grant pass the dispatcher checks the rules its maps
keep between them, such as a placed train holding the lock on its block; a
rule broken now and not at the last check publishes
`tc49/layout/power_wanted` `{power: draining}`, as a person's press would, and
is written to the dispatcher's stderr as `dispatcher: lock table: …`. It grants
nothing from that moment: power still reads `on` until `layout` answers, and the
hold lasts until `state/power` reads anything else or a person presses `on`
([#1087](https://github.com/rails49/control/issues/1087)). A rule still broken
does not drain again, so a person turning the power on is honoured
([#811](https://github.com/rails49/control/issues/811)). The broken rules
also go on `state/broken` whenever the list changes, and the run view's band
shows each as `dispatcher: <rule>` for as long as it is listed
([#1118](https://github.com/rails49/control/issues/1118)).

The **dispute check** is the lock table's: a block with a sensor whose
`occupied` reading no train explained when it came is named on
`state/disputed` for a person to walk, and so is a block that reads occupied
where no train occupies it and no move enters it. What explains a reading is
in [GOALS.md](GOALS.md#what-the-app-is-assumed-to-be-told). They place what
they find, and a clear reading ends an entry too.

For a placement the simulator reads clear each block and each sensor its own
detectors last read occupied for the train and reads nothing occupied, so a train
it stands anywhere is disputed by nothing it says. The rule is written for the layout that detects
occupancy, which is the binding that decides
([ADR-0030](adr/0030-the-physical-railroad-is-the-normative-binding.md)).

### Asset store

*Serves* the CRUD contract above. It is not on the bus: it publishes nothing
and subscribes to nothing. That is why it exists as a second contract —
components need answers to queries, and the bus has no request and reply.

### How these contracts grow

The contracts above are what runs now, and they are not final.
[GOALS.md](GOALS.md) describes the whole system. Two decisions still to come
will extend these contracts, and they are listed here so that no footprint
above is read as the last word. Two others have already landed: the scheduler
reads the layout and subscribes to `tc49/dispatch/#`, spent early on holding
facing rather than on a generator
([ADR-0036](adr/0036-the-scheduler-is-an-app-the-panel-is-a-view.md)), and
the layout interface works out every speed of a train it drives from the
block's fields and the far signal's aspect, and `move` carries no speed,
since the braking curve and the detector geometry live there
([#1659](https://github.com/rails49/control/issues/1659),
[#1664](https://github.com/rails49/control/issues/1664)). No app turns
a grant into a speed.

| Growth | Why | Where |
| --- | --- | --- |
| The scheduler **invents traffic** | continual generated traffic has to name an idle train and a reachable destination, which is what it now reads the layout for; the dispatcher stays the single feasibility authority | [ADR-0028](adr/0028-the-scheduler-knows-where-trains-stand.md) |
| Transits **vary in length** on real steel | the simulator's fixed delays are its own stand-in for travel time, not the model's unit of time | [ADR-0047](adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md) |

Neither adds a component, a writer or a query, and neither did the speed:
each lands on a topic that already exists, or on a state topic under a
component that already writes there, so the single-writer rule, the split
between event and state topics, and the prefix-filter rule all stand
unchanged.

One earlier change did not manage this, and is worth naming because the same
claim was once made of it. Taking a person's gesture off a page added the `ui`
role, a topic and an inbound path, and rule 1 had to be restated in terms of
roles rather than components before two browser tabs were admitted at all
([ADR-0035](adr/0035-a-topic-has-one-writing-role.md); the role itself has
since dissolved into the browser-writable mark,
[#263](https://github.com/rails49/control/issues/263)). The split between
event and state topics came through untouched, and was what showed where the
problem was.

Locking two blocks ahead instead of one
([ADR-0026](adr/0026-two-blocks-ahead-is-full-speed.md)) is not in the table,
because it is not a contract change: it is a parameter of the incremental
strategy behind the seam of
[ADR-0005](adr/0005-seam-at-locking-strategy.md).

## The trace

The trace is a **tap on the bus**: a subscriber to `tc49/#` that writes one
JSONL line for each event delivered, in delivery order, which is deterministic
on the in-process binding the harness wires it on. There is no separate
channel for tracing. The events the trace records are the events the
components exchange, so a UI later subscribes to exactly what the trace has
already shown to be enough.

Each line is flat: `{"time": …, "event": …, …payload}`. `event` is the
topic's leaf, which the inventory ([BUS.md](../../bus/docs/BUS.md#event-inventory)) keeps
unique — except on a **device row**, where it is the key past
`tc49/layout/state/`, `wanted/point` or `device/point`: the address is
trailing levels rather than a leaf, so a leaf there would be an accessory
number and would lose the row it belongs to
([ADR-0043](adr/0043-the-layout-interface-is-a-core-app-and-hardware-hangs-under-it-by-address.md)).
The two namings share one namespace, so a name still names one row. `time` is
stamped by the tap from the run clock as it records: float seconds since the
run started, simulated in batch and wall live (ADR-0047). It is the tap's own
observation, and not the `at` a state payload carries: the two are read off
one clock and a line shows both, `time` saying when the event was delivered
and `at` when the value was published. The keys are always in the same order — `time`,
`event`, then the event's fields in inventory order — which is what lets two
runs be compared byte for byte
([ARCHITECTURE.md](ARCHITECTURE.md#tests)).

A payload field the inventory does not list raises, which is a promise about
what the **apps** write. That strictness is the harness checking app
discipline against the inventory, not consumer behaviour — a consumer ignores
an unknown field (the openness rule). Apps deploy independently now
([ADR-0059](adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md)
decision 5) and the tap does not deploy with them: it lives in `bench`, on the
in-process bus the harness wires, so the tap and every app it records are one
build of this repository and there is no older tap for a newer publisher to
take down. It therefore **stays strict**. A row or a field it raises on is one
the inventory is missing, and the fix is to add it to `bus.inventory`.

On the topics a client writes, the tap records what it was given: the
inventory's fields in order, then anything else, and a payload that is not an
object under `payload`. That line is the whole record of a frame the
dispatcher drops
([ADR-0034](adr/0034-the-bridge-enforces-the-topic-the-dispatcher-the-payload.md)).

`metrics(trace)` depends on nothing but the trace, and **every metric is
derived from recorded events**. Makespan comes from the `request_admitted` and
`request_completed` stamps and latency from the same pair, utilization from
the span between `lock_granted` and `lock_released`, throughput from the
`move` commands per simulated minute, and the stall report from the last
`grant_refused` of each request that never completed. An event that stops
being published therefore breaks a metric and fails a test rather than going
unnoticed. The derivations live in [bench/METRICS.md](bench/METRICS.md).
