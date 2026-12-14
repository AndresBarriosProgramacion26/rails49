# The layout, the roster, and the scenario file

The layout is the durable railroad as the apps consume it: blocks, connections,
transits, and which transits are `concurrent`. It is **derived**, never
authored — the drawing is the source of truth
([DRAWING.md](DRAWING.md), [ADR-0015](../adr/0015-drawing-is-the-source-of-truth.md)),
and `get` derives the layout from it and runs the validator, so components read
it unchecked. A **roster** file names the **cars** the railroad owns and the
trains made up from them, and with the drawing it is the whole of what a run is
built from ([#171](https://github.com/rails49/control/issues/171)). Each car
names a **model** in the installation's **catalogue**, which sits outside
`layouts/`: a model is what a product *is*, and a product does not become a
different product on another layout, so every railroad reads the same ones
([ADR-0045](../adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)).
A **scenario** file names a layout and adds where its trains stand and a fixed
request list: it is the **harness's** document, read off disk by `tc49 bench`
and `bench/replay.py` and served on no route. The split is what lets one railroad carry
many benchmark runs, and it makes the benchmark CLI's argument a single
scenario path.

Terminology follows [GLOSSARY.md](../../GLOSSARY.md); the semantics of what these
describe are in [GOALS.md](../GOALS.md) and
[DISPATCH.md](../dispatcher/DISPATCH.md).

```
catalogue/<model>.yaml                          # what a product is
catalogue/<model>.jpg                           # its photo, where one was taken
decoders/<addr>.yaml                            # what one decoder has measured
installation.yaml                               # the installation's settings; its report_delay is entered by hand
layouts/<layout>.drawing.yaml                   # the railroad, drawn
layouts/<layout>.roster.yaml                    # the cars it owns, and its trains
layouts/<layout>.script.py                      # the script its translator loads
layouts/<layout>.clock.yaml                     # the start time and speed-up its fast clock is loaded at
layouts/<layout>.settings.yaml                  # its settings: the point gap, short_blocks and without_sensors
timetables/<layout>/<timetable>.timetable.yaml  # e.g. crossover-yard/evening
scenarios/<layout>/<scenario>.scenario.yaml     # e.g. reversing-loops/meet
```

Those paths are the store's, read from wherever it is rooted, and there are
**two roots that never meet**. Every one of them but the photo names a
document — the YAML somebody edits, or the Python a railroad's translator
loads. `catalogue/<model>.jpg` is the JPEG itself, kept beside the model's
document and answered byte for byte, and it is the one thing the store holds
that is not a document ([SYSTEM.md](../SYSTEM.md#asset-store),
[#630](https://github.com/rails49/control/issues/630)).

An **installation's store is `~/tc49/`**, and holds the documents somebody's
own railroad is made of, with the photos hanging off them. Visible and stable
rather than an XDG data directory: it is a repository a person clones, pushes
and looks at, not a cache a system may throw away and rebuild.
`--store <path>` and `TC49_STORE` override it, the flag winning, and
`tc49 serve` reads no other root
([#320](https://github.com/rails49/control/issues/320)).

The **fixtures are the harness's**, under this checkout's `bench/`: what the
benchmark runs on and not an installation's data
([#319](https://github.com/rails49/control/issues/319)). `tc49 bench`, `tc49
sweep` and `tc49 layout show` find them by searching for the checkout they are
running in, so no store of anybody's can move a number in
[BENCHMARKS.md](../bench/BENCHMARKS.md). Serving them to the apps is
`tc49 serve --store bench`, which is what `scripts/dev.sh` does.

**Nothing seeds a store and an empty one is an ordinary state.** A fresh
installation has drawn no railroad: the store lists nothing, catalogues
nothing and answers an empty roster, the server comes up and answers `[]`, and
a railroad asked of it by name is a 404. The directories under the root
are made by the `put` that needs them, so the first drawing somebody saves is
what fills the store. A fixture copied in on first run would be a document the
person did not make and cannot tell from one they did.

To read a railroad's topology, print it:

```
uv run tc49 layout show crossover-yard
```

That is the review a committed layout file used to give in a diff: blocks with
their lengths, terminal blocks marked, and every connection's transits and
concurrent pairs.

Scenario files are YAML and hand-authored, so comments do real work there;
requests nest two levels deep, which TOML expresses far less readably. A Python
DSL was rejected outright: it would stop scenarios being data that can be
generated, diffed, or read by a future UI.

## The derived layout

What derivation produces, and what the validator checks — the shape every app
reads, shown as the document `Layout.from_document` takes:

```yaml
layout: crossover-yard
units: mm

blocks:
  up_w: { length: 3200, signals: { B: "41" }, passing_speed: 80, stop_position: centered }   # only the signalled ends and the fields the drawing gives

connections:
  crossover:
    transits:
      up_straight: [up_w.B, up_e.A]
      dn_straight: [dn_w.B, dn_e.A]
      up_to_dn:    [up_w.B, dn_e.A]
      dn_to_up:    [dn_w.B, up_e.A]
    concurrent:
      - [up_straight, dn_straight]
    points:                          # only where the drawing gives addresses
      up_to_dn:
        - { addr: "12", position: thrown }
```

- **Block ends** are written `<block>.A` / `<block>.B`. A block has exactly two
  ends, and each end belongs to **exactly one** connection. That is a real
  modelling constraint, not a notational one: it is why a siding cannot hang off
  the middle of a station track (its turnout is part of the connection at one
  *end* of that track), and why station-A is a single connection rather than two
  throats.
- **Terminal blocks are derived, never declared** — a block is terminal iff only
  one of its ends appears in any connection.
- **Transits are always named**, mapping a name to an unordered end-pair. Names
  are mandatory even where nothing references them: they give the system a
  readable identity — `crossover.up_straight` in the event trace, in
  lock-granted logs, in test assertions and error messages — rather than an
  end-pair the reader must decode.
- **`concurrent` names the exceptions.** Every pair of transits at a connection
  conflicts unless listed; see
  [ADR-0006](../adr/0006-conflicts-declared-by-inversion.md) for why it points
  this way. In a drawn railroad nothing declares it: a pair is concurrent only
  where the two ways share no symbol, which is composition, not authoring.
- **Lengths** are load-bearing only for the admission fit check — does the train
  fit the blocks it may arrive in. Transit length is not modelled at all: every
  transit costs the same fixed delays, whatever it is and whatever crosses it
  ([DISPATCH.md](../dispatcher/DISPATCH.md#time-model)).
- **There are still no turnouts in the layout, but there are their addresses.**
  A connection is abstract; the turnouts it is realized by live in the drawing
  and are dropped by derivation, so turnout switching time is not merely
  ignored but inexpressible here. What derivation keeps is `points`: for each
  transit that needs any, the address of every point along its way and the
  position that way wants it in
  ([ADR-0031](../adr/0031-the-layout-carries-the-points-a-transit-needs.md)).
  A point address names no system, as a signal's does not below: it is the
  string the drawing carries and the hardware answers to, and whatever is
  wired acts on the addresses it recognises
  ([DRAWING.md](DRAWING.md#hardware-ids),
  [ADR-0059](../adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md)).
  That is what the dispatcher publishes on `align`, and with the signals below
  it is the whole of the hardware the layout knows about — a point has an
  address and a position here, never a shape, a position on the canvas, or a
  switching time.
  Connection *length* is likewise absent — a connection can be metres of track,
  as the `reversing-loops` return loop is, but a train transits it and can
  never stop in it.
- **A block end carries the address of the signal standing at it**, under
  `signals` on the block and keyed by the end, `A` or `B`. It is the drawing's
  ([DRAWING.md](DRAWING.md#hardware-ids)), a signal being fixed wiring whose
  address is typed on the drawing the way a turnout motor's is
  ([ADR-0022](../adr/0022-a-symbol-carries-its-hardware-address.md)), and
  derivation carries it here so the layout answers which signal stands at an
  end without reopening the drawing. A block may signal one end, both, or
  neither: an end nothing ever leaves carries none, a signal that could only
  show `stop` being furniture, so an unsignalled end is absent rather than
  empty. A key that is no end of that block is refused at load, naming the
  block. The value names no system, the point rule of
  [ADR-0059](../adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md);
  two ends may share one, and then two signals show one aspect together, as
  two points on one address move together. `Layout` reads it as `signal_at`,
  keyed by the `<block>.<end>` form every other end here is written in.
  `layout` is what reads it: on each picture of the aspects the dispatcher
  publishes it writes the signal standing at each signalled end, and skips the
  ends that carry none ([layout/README.md](../layout/README.md#aspects)). No
  committed railroad signals an end, so `signal_at` is empty for every railroad
  in `layouts/` and nothing is written for any of them.
- **A block may carry its passing speed, stopping speed and stop position**,
  under `passing_speed`, `stopping_speed` and `stop_position` on the block
  (GLOSSARY.md, **Passing speed**, **Stopping speed**, **Stop position**).
  They are the drawing's, written as it gives them
  ([DRAWING.md](DRAWING.md#block-speeds-and-stop-position)). There is one set
  per block, holding for both directions. A speed is scale km/h above 0 and at
  most 500; `stop_position` is `far` or `centered`. Anything else is refused
  at load, naming the block and the field, and a field the block does not give
  is absent. `Layout` reads them as `passing_speed`, `stopping_speed` and
  `stop_position`, each keyed by block name and holding only the blocks that
  give one, a speed as a float. A caller asks `passing_speed.get(block)`
  (none: no limit), `stopping_speed.get(block, STOPPING_SPEED_KMH)` (30) and
  `stop_position.get(block, FAR)`. Nothing reads them yet.
- **`points` names transits, and only some of them.** Every key under it is a
  transit of the same connection, checked at load. A transit whose way crosses
  no point is absent rather than empty, as is the whole `points` key where a
  connection has none, the same way `concurrent` and `units` are absent when
  they have nothing to say. A point wearing no address is omitted too: the
  drawing is where an unaddressed point is reported, and the layout carries
  only what can be thrown.
- **A point at a reported address carries `reported: true`**, and every other
  point leaves the key out; any other value is refused at load. The drawing
  lists the reported addresses ([DRAWING.md](DRAWING.md#hardware-ids)), and
  `Point.reported` reads it
  ([ADR-0097](../adr/0097-a-reported-point-lies-where-device-point-says-and-a-train-waits-for-it.md)).

## Catalogue schema

```yaml
model: sbb-ae66           # the key: the file's name, what cars name; never shown
name: Ae 6/6              # what a person reads, any characters; absent reads as the key
scale: H0                 # Z | N | TT | H0 | S | 0 | 1 | G, a string; optional
kind: locomotive          # locomotive | passenger | freight | special
length: 230               # mm, the same units as a block
decoder: true             # optional; absent reads as true where functions are listed
acceleration: 30          # scale km/h per second; optional, absent reads as 30
deceleration: 45          # scale km/h per second; optional, absent reads as 45
max_speed: 120            # scale km/h; optional, absent reads as 60
full_power: 33            # % of max_speed; optional, absent reads as 33
notes: |                  # optional, free text
  Märklin 39364, SBB green.
functions:                # function number -> what it does on this product
  "0": { name: Headlights }                  # mode absent reads as latching
  "2": { name: Horn, mode: momentary }
  "4": { name: Shunting, mode: off }         # kept off, on no throttle
```

- **One file per model, and the catalogue is the installation's**, not the
  railroad's: two railroads owning the same item read one entry, and a model
  is a resource the store serves, diffable the way a drawing is and edited
  rarely. The file names itself, and that name is what every car refers to it
  by, so a `model:` that disagrees with the path is refused.
- **`model` is the key and `name` is what a person reads.** The key is minted
  once, when the model is created, and never changes on a rename, so no car
  has to be rewritten. The name may hold any character, `Ae 6/6` included,
  and is a non-empty string after trimming; absent, the key is the name. A
  `PUT` giving a name
  another model in the catalogue already has is refused:
  `there is already a model 'Ae 6/6'`.
- **`scale` is one of eight strings.** YAML reads `scale: 0` as an integer,
  so a number is refused with `scale must be a string — write scale: "0"`,
  as a function number written as an integer is.
- **`decoder` is a boolean**, and a model with none lists no functions:
  `decoder: false` beside a `functions:` is refused. Absent, it reads as true
  where functions are listed and false where none are.
- **`notes` is free text**, the model's: what the product is, as opposed to a
  car's notes, which are the item's.
- **`acceleration`, `deceleration` and `max_speed` are the locomotive's
  momentum and maximum speed**: how fast its speed rises and falls, in scale
  km/h per second, and how fast it may run, in scale km/h. Each is optional;
  where neither the car nor its model gives one, acceleration is 30,
  deceleration 45 and maximum speed 60. Each, where given, is a number above
  0 and at most 500; a bool, a string, a value that is not finite, 0, a
  negative value or one over 500 is refused, naming the field and the model
  or car: `model 're460': max_speed must be a number above 0 and at most 500,
  got 0`. Any kind may carry them; only a locomotive's are read
  ([#1562](https://github.com/rails49/control/issues/1562)).
- **`full_power` is the locomotive's full-power speed** (GLOSSARY.md,
  **Full-power speed**), as a percentage of its `max_speed`: the speed up to
  which it speeds up at its full `acceleration`. It is optional; where
  neither the car nor its model gives one it is 33, and 100 means a constant
  rate up to the maximum speed. Where given, it is a number above 0 and at
  most 100; a bool, a string, a value that is not finite, 0, a negative value
  or one over 100 is refused, naming the field and the model or car:
  `model 're460': full_power must be a number above 0 and at most 100, got 0`.
  `GET /catalogue/<model>` returns it as stored, absent where absent; the
  default is filled in where the roster is read. Any kind may carry it; only
  a locomotive's is read
  ([#1574](https://github.com/rails49/control/issues/1574)).
- **A model no roster uses can be deleted**, with its photo:
  `DELETE /catalogue/<model>`. One a car or a train entry in any railroad's
  roster names is refused, naming each place:
  `model 'Ae 6/6' is used by railroad 'demo': car 'Ae 6/6 11401'; railroad 'station-2': train 'IC 721'`
  ([#976](https://github.com/rails49/control/issues/976)).
- **A model's photo is a second file, and the only one here that is not a
  document.** The picture is kept as `catalogue/<model>.jpg` beside the YAML,
  the bytes as the camera took them and re-encoded by nothing. The document
  says nothing about it, so a model has a photo exactly where the file is
  there and one nobody has photographed carries no field saying so. The photo
  is the model's and never a car's: two cars of one product show one picture,
  as they read one length
  ([SYSTEM.md](../SYSTEM.md#asset-store),
  [#630](https://github.com/rails49/control/issues/630)).
- **`functions` is a name on a number**, and the names are the installation's
  own. What model trains implement varies enormously and cars have functions
  too — a track-cleaning car's vacuum, coach lighting — so what a number is
  called is written per model. Nothing commands one: a model records what a
  function *means* (ADR-0045).
- **No value list.** A function is one bit on the wire wherever it was
  checked, so the desired row carries a boolean and a model naming `low` and
  `high` would be naming states no translator could send
  ([ADR-0063](../adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md)).
  What people mean by a range is decoder configuration, a different capability
  that would be a different row. A `values:` is an unknown key like any other
  here and is ignored.
- **A function is latching, momentary or off**: on at one press and off at
  the next, on only while the throttle's button is held, or kept off by
  control and shown on no throttle, for a key that changes how the decoder
  drives, such as a shunting or momentum key (GLOSSARY.md, **Function**).
  `mode` absent reads as `latching`; anything but the three words is refused:
  `model 'sbb-ae66': function '4': mode must be 'latching', 'momentary' or
  'off', got 'hold'`. `GET /rosters/<name>/trains` leaves an `off` function
  out of a train's functions, and `layout` writes it off each time the
  railroad is built.
- **The function number is written as a string**, because YAML integer keys
  and JSON object keys do not agree. It is refused with that message rather
  than silently coerced.
- **An installation with no `catalogue/` knows no models**, which is not a
  fault: a railroad whose cars name no model needs none.

## Decoder schema

```yaml
addr: "11"
make: lenz-silver-plus-mini   # make, cvs and set_at: all three, or none on a decoder never set
cvs: {"2": 2, "3": 0, "4": 0, "5": 84, "6": 43, "29": 6, "51": 0}
set_at: "2026-12-01T19:02:11Z"
measurements:             # newest last
  - {at: "2026-12-02T20:14:05Z", fraction: 0.3, direction: forward, speed: 707.7, block: up_w, entry: up_w.A, seconds: 2.402, length: 1700, cars: 4}
```

- **One file per decoder address, and the decoders are the installation's**,
  like the catalogue: every railroad whose roster has a car at that address
  shares the file (GLOSSARY.md, **Decoder**). Two railroads that give one
  address to two different locomotives share one file.
- **`addr` is the file's own name**, as text. A document whose `addr` is not
  its file's name is refused.
- **A document has `addr` and `measurements`, and `make`, `cvs` and `set_at`
  all three or none.** A decoder that control never set has none of the
  three. A document with any other field, or with one or two of the three,
  does not read.
- **`make` is the name of a decoder make file control ships** (GLOSSARY.md,
  **Decoder make**). A record naming a make this build does not ship does not
  read.
- **`cvs` maps a CV number to the value control last wrote to it**, or, for
  the start CV of a make with a mid CV, the value it read. A value is a whole
  number from 0 to 255, and the map is not empty. The CV number is written as
  a string, `"1"` to `"1024"` with no leading zero, because YAML integer keys
  and JSON object keys do not agree; an unquoted number is refused, as a
  function number is.
- **`set_at` is when control last wrote the top-speed CV**, in UTC as text,
  `YYYY-MM-DDTHH:MM:SSZ`, as a measurement's `at`.
- **`measurements` are timed passes, newest last**, possibly none. Each has
  exactly these fields:
  - `at`: UTC, as text, `YYYY-MM-DDTHH:MM:SSZ`;
  - `fraction`: the magnitude of the fraction written, above 0 and at most 1;
  - `direction`: `forward` where a positive fraction was written, `reverse`
    where a negative one was;
  - `speed`: `length ÷ seconds`, in mm/s on the track, rounded to 0.1;
  - `block`: the block the pass was timed in, not empty;
  - `entry`: the end the train entered by, `<block>.A` or `<block>.B`, an
    end of `block`;
  - `seconds`: the pass's time, a finite number above 0, rounded to 0.001;
  - `length`: the pass's length, a whole number of mm from 1;
  - `cars`: the train's cars, a whole number from 1.
- **At most 50 measurements in each bin of fraction**, whatever their
  directions. A bin is 0.05 of fraction wide, 20 in all, and fraction 1 falls
  in the last. A new measurement drops the oldest of its bin while that bin
  holds more than 50, and a document with more than 50 in one bin does not
  read.
- **The `curves` app fits each locomotive's speed curve from it**
  (GLOSSARY.md, **Speed curve**). With no measurements the curve is the line
  from 0 to 250 km/h at full, at the installation's scale. With measurements,
  where the highest point fitted from them is at full, from passes at full,
  that point is the curve's speed at full. Otherwise the curve's speed at
  full is 250 km/h at the scale, or the line from the origin through its
  highest fitted point where that runs faster there. A pass under half the
  decoder's usual speed for its fraction, where the train stalled, is left
  out of the fit and kept in the record.

| Route | Answer |
| --- | --- |
| `GET /decoders` | `{"decoders": {"<addr>": <document>, …}}`, `{}` where there is no `decoders/`; a file that does not read is left out and logged |
| `GET /decoders/<addr>` | the document; 404 where there is none, 400 where the file does not read |
| `PUT /decoders/<addr>` | body the whole document: checked as a read is, written in place of what was, and answered as the document written; 400 where it does not read, or where its `addr` is not the route's |
| `POST /decoders/<addr>/measurements` | body one measurement: appends it, keeps the newest 50 of its bin, keeps `make`, `cvs` and `set_at`, and answers the document written |

`/decoders/<addr>` takes `GET` and `PUT`, and any other method on it is
answered as a route the store does not have. A `POST` or a `PUT` makes the
file where there is none. A body that does not read is a 400 and writes
nothing, and so is an address that is empty or starts with `.`. A file that
does not read, one naming a make this build does not ship among them, is left
out of `GET /decoders`, and a `POST` to its address is a 400 until a `PUT`
replaces it. Nothing on `/decoders` arms the backup, and the push timer
commits what a `POST` or a `PUT` moved ([BACKUP.md](BACKUP.md)). The `curves`
app reads every decoder at each build, posts a measurement at each timed
pass, and is the one caller of `PUT`; the stock view reads one decoder.

## Roster schema

```yaml
roster: reversing-loops

cars:
  re460_1: { model: sbb-re460, addr: "460" }
  re460_2: { model: sbb-re460, addr: "461" }
  ic_1:    { model: sbb-ic2000 }
  ic_2:    { model: sbb-ic2000, length: 285 }   # an override
  re460_3: { model: sbb-re460, addr: "462", max_speed: 140, acceleration: 20 }
  re460_4: { model: sbb-re460, addr: "463", full_power: 50 }
  ic_3:    { model: sbb-ic2000, notes: "chipped buffer" }
  cam_1:   { model: sbb-ic2000, camera: "http://192.0.2.58/media/?action=stream" }

trains:
  ic_721:
    colour: orange
    priority: 2
    cars:
      - { car: re460_1 }
      - { car: ic_1, orientation: reverse }
      - { car: ic_2 }
  ore:
    colour: purple
    cars:
      - { car: re460_2 }
      - { model: hbis }            # one of these, and nothing more to say
      - { model: hbis }
```

- **A roster belongs to the railroad**, not to a run: it sits beside the
  drawing as `layouts/<id>.roster.yaml` and every scenario over that railroad
  places trains from it. That is what makes a train's length one fact rather
  than one per scenario ([ADR-0039](../adr/0039-a-train-may-be-off-the-layout.md)).
- **A car always names a model**, and zero overrides is the ordinary case. Any
  model field may be overridden on a car; **the merged result is what is
  validated**, so a car is complete however it was written. A car carries
  `acceleration`, `deceleration`, `max_speed` and `full_power` always: its
  own, else its model's, else the defaults above, with the model's range. A car naming no
  model, or one the catalogue has not, is refused. Scratch-built stock earns a
  model of its own rather than a second kind of car.
- **A car's own `functions` replace its model's whole list**, not one function
  at a time. A car whose decoder maps a key differently from its model, or
  that marks a function `off` that its model does not, lists all of its
  functions.
- **`addr` is the number programmed into the decoder**, naming no system as a
  point's does not, and absent where a car has no decoder. It is programmed
  once and generally kept, and it is the same number whichever command station
  sends the packet, so a railroad changing command station rewrites nothing
  ([ADR-0045](../adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)).
  Two cars on one railroad sharing one are refused: both answer the same
  packet and no run can tell them apart. Written as a string, so `460` and
  `"460"` cannot be one address spelled two ways.
- **`camera` is the URL of the MJPEG stream of the camera a car carries**:
  scheme `http`, a host, an optional port and an optional path and query, as
  `http://192.0.2.58/media/?action=stream` or
  `http://cam:8080/?action=stream`, and absent where the car carries none —
  what makes it a **camera car**
  ([ADR-0082](../adr/0082-the-camera-cars-picture-is-relayed-by-the-camera-app.md)).
  A string, not coerced, as `addr` is, and kept as written. Refused with the
  car named: any scheme but `http`, no host, a login (`user@` or
  `user:password@`), a fragment, whitespace, and a port outside 1–65535. The
  login is the camera app's environment (`TC49_CAMERA_USER`,
  `TC49_CAMERA_PASSWORD`), never the store. Two cars naming one URL are
  refused, naming both, as two cars on one address are; URLs are compared as
  written. It is the item's, never the product's: `camera` on a model or on a
  train's entry is an unknown key and is ignored, so an entry naming a model
  carries no camera. A train's camera is its first camera car's, head first,
  and `GET /rosters/<name>/trains` says only whether it has one — never its
  URL.
- **`notes` on a car are the item's own**, a string, and not an override of
  the model's: both are kept, and the merge replaces neither with the other.
- **`cars:` holds identified stock**, and a train's entry names **either a car
  or a model** ([ADR-0061](../adr/0061-stock-with-nothing-of-its-own-is-named-by-its-model.md)).
  An item earns a name where there is something to say about it — an address,
  or a field corrected on that item — and anything else is named by its model
  where it is used: ten identical hoppers have nothing to tell one from
  another, so ten names would be a distinction the file then asks a person to
  maintain. An entry naming a model builds a car from it with no address and
  nothing overridden, so length, kind and functions derive exactly as they do
  for a named car. Naming both, or neither, is refused.
- **A car stands in at most one train.** A car named by entries of two trains
  is refused as `roster '<railroad>': car '<car>' is in trains '<a>' and
  '<b>'`, the first two in document order: a write for either would reach the
  train the other is running in
  ([#1067](https://github.com/rails49/control/issues/1067)). An entry naming a
  model builds its own car and is not counted.
- **`cars:` under a train is ordered, head first.** `orientation` is `forward`
  or `reverse` and defaults to `forward`; `reverse` says the car's forward
  end points toward the train's rear, so a top-and-tail set is a reversed
  locomotive at the end.
  The word rather than a boolean: `forward`/`reverse` is self-documenting
  where `true`/`false` is cryptic.
- **`colour` is required**: what the train's route and marks wear on the
  panel. It is one of `orange`, `purple`, `brown`, `pink`, `olive`, `teal`,
  `navy`, `magenta`, `gold` and `maroon`, and that order is the order a new
  train is given one in. A train naming none is refused as `<where>: names no
  colour`, and one naming another as `<where>: colour must be one of …, got
  …`. Nothing in the dispatcher, scheduler or layout reads it.
- **`priority` is optional and absent means lowest.** Lowest number highest
  among the numbers that are present, and no default number is written into a
  document.
- **A train's length and kind are derived, never authored.** Length is the sum
  of its cars. Kind comes from the kinds of the cars it hauls, ignoring
  locomotives: every hauled train has one, so counting them would make every
  train `mixed`. Exactly one kind hauled gives that kind, more than one gives
  `mixed`, and none gives `light engine`, which is a real move rather than a
  degenerate case. The two lists differ: `locomotive` is never a train's kind,
  and `mixed` and `light engine` are never a model's. A block's `admits` lists
  train kinds, so an engine shed takes `[light engine]` and never
  `[locomotive]`
  ([ADR-0046](../adr/0046-a-blocks-role-and-filter-are-advice-to-the-generator.md)).
  A train that states a length is refused — two ways to know one length is
  the field that rots. Every library train is one synthetic `bench-<length>`
  car.
- **Unknown keys are ignored, not refused**, at every level of both stock
  documents. A field for the manufacturer, or the shelf a locomotive lives on,
  may be added and is ignored. This is deliberately the
  opposite of the drawing and the scenario, which stay strict: stock is a
  person's own catalogue of physical things and grows fields that no version
  of this software will ever read. What is *required* is still required, so a
  misspelt `trains:` is a refusal and not a silently empty railroad.
- **Being on the roster is being *known*, which is not being *placed*.** A run
  built from a railroad has every train off the layout until a person puts one
  on it, and a railroad with no roster file owns nothing yet — a drawing made
  this morning, which is not a missing railroad. Neither document carries live
  state.

## Clock schema

A railroad's clock is the start time and the speed-up its fast clock is
loaded at
([ADR-0090](../adr/0090-layout-publishes-the-fast-clock-and-the-railroad-keeps-its-start-and-speed-up.md)):

```yaml
start: '06:30'   # "HH:MM", quoted: YAML reads a bare 12:30 as a number
speed_up: 8      # fast-clock seconds per real second, greater than 0
```

Both fields, and nothing else. `layout`, or the simulator in its place,
writes it when a person sets the clock (`tc49.lib.clock_row`): a new
time's time of day becomes `start`, rounded down to the minute, and the speed-up is the one the
clock runs at. It is never written as the clock runs. A railroad with no clock
document starts at the box's wall time of day at a speed-up of 1, and nothing
is written until somebody sets it. One that does not read is said in the log
of whichever of the two loaded it and treated as none. Copy carries it with
the drawing, roster and script.

## Settings schema

A railroad's settings, its point gap, `short_blocks` and
`without_sensors`
([#1126](https://github.com/rails49/control/issues/1126),
[#1132](https://github.com/rails49/control/issues/1132),
[#1286](https://github.com/rails49/control/issues/1286),
[#1316](https://github.com/rails49/control/issues/1316)):

```yaml
point_gap: 1.5   # seconds, 0 to 5, `layout` waits after a point command
short_blocks: false   # whether a route may use a block shorter than the train
without_sensors: false   # whether the railroad runs without sensors
```

`point_gap` always,
`short_blocks` and `without_sensors` each `true` or `false` or not at all,
and nothing else. `layout`
writes it when a person sets any of them
(`tc49.lib.settings`); the simulator in its place reads it at each build and
writes it as `layout` does. A railroad
with no settings document is loaded at a point gap of 0.5 s, and one without
`short_blocks` or
`without_sensors` at `false`; nothing is written until somebody
sets it. One that does not read is said in `layout`'s
log and treated as none. Copy and delete carry it with the clock.

## Timetable schema

A railroad's timetables are one document each, at
`timetables/<railroad>/<name>.timetable.yaml` in the store
([#1345](https://github.com/rails49/control/issues/1345), [#1365](https://github.com/rails49/control/issues/1365)):

```yaml
timetable: evening       # the name in the path
layout: crossover-yard   # the railroad in the path
start: "06:00"           # "HH:MM", quoted: YAML reads a bare 12:30 as a number
repeat: "1d00:00"        # from the start to where it begins again

trains:                  # where each train stands at the start
  freight_1: { at: yard_w, facing: A-to-B }

entries:
  - { at: "06:02", train: freight_1, to: [dn_e, up_e], dwell: 2, description: meets the express }
  - { at: "06:10", train: freight_1, turn: true }
  - { at: "06:12", train: freight_1, to: [yard_w.B] }
```

All six fields, and nothing else. `trains` may be an empty map and `entries`
an empty list.

- `timetable` and `layout` are text, not empty, with no `/` and no leading
  `.`.
- A time and a length are written in the time form `[<day>d]HH:MM`, as text:
  `<day>` a whole number without leading zeros, `HH` `00`–`23`, `MM`
  `00`–`59`. Leaving out `<day>d` means day 0, so `06:00` and `0d06:00` are
  the same time, and `1d06:00` is a day later. The store writes day 0 without
  `0d`.
- `start` is a time in the time form on day 0, so the store writes it
  `"HH:MM"`.
- `repeat` is a length in the time form, greater than 0: the time from
  `start` to where the timetable begins again. A new timetable is written
  with `1d00:00`. A document without it, or with `00:00`, does not read.
- Each entry's `at` is a time in the time form, from `start` to before
  `start` plus `repeat`. With a start of 06:00 and a repeat of `1d00:00`, the
  last minute is `1d05:59`, and `05:59` does not read.
- `trains` maps a train to `at`, the block it stands in, and `facing`,
  `A-to-B` or `B-to-A`. Both fields, and nothing else.
- An entry has `at`, `train` and one of `to` or `turn: true`, not both.
  - `to` is a non-empty list of arrival ends, each `<block>.<end>` or a bare
    `<block>` meaning either end.
  - `turn: true` is a turn-round.
  - `dwell` is a whole number of fast-clock minutes, 0 or more, and 0 where
    left out. It goes only with `to`.
  - `description` is text and may be left out.
  - Any other key is refused.

Entries are in order of `at`, so with a start of 22:00 an entry at `1d01:00`
comes after one at 23:00. Entries in the same minute keep the file's order. A
file out of order is sorted when read, not refused. A file with an entry
outside the repeat is refused, and so is a `PUT` of one, with the reason:
`entry 1: 'at' is 05:59, before the start 06:00`.

The document is checked for shape only (`tc49.lib.timetable`). A block or a
train the railroad does not have is not refused. The store also refuses one
whose `timetable` or `layout` is not the name or the railroad in its path.
Copy and delete of a railroad carry its timetables, a copy's with `layout`
naming the copy. The store writes `start`, `repeat` and each `at` in double
quotes, and text outside ASCII as itself.

## Scenario schema

```yaml
scenario: meet
layout: crossover-yard

trains:
  freight_1: { at: yard_w, facing: A-to-B }

requests:
  - { train: freight_1, from: yard_w.B, to: [dn_e, up_e] }
  - { train: freight_1, from: A,        to: [yard_w.B],   at: 12 }
```

- **`layout:` names the railroad id**, not a path — the same string the
  drawing's own `drawing:` key carries. The loader resolves it to
  `layouts/<id>.drawing.yaml`, so a scenario can move between directories
  without rewriting.
- **A scenario reaches a run two ways, and both are the harness's**:
  `tc49 bench` builds a batch run from it, and `bench/replay.py` replays
  it as the gestures a person would make — a placement per train, then the
  requests in the file's order
  ([#171](https://github.com/rails49/control/issues/171)). A gesture carries no
  departure end, so a replay cannot state `from` and a scenario whose `from`
  contradicts its facing replays by the facing.
- **A scenario places trains it does not own** — id, starting block, facing.
  The train itself is the railroad's roster's and so is its length, so a
  scenario naming a train the roster does not have is refused at load. A train
  the roster has and the scenario does not place starts **off the layout**,
  which is an ordinary state rather than a fault
  ([ADR-0039](../adr/0039-a-train-may-be-off-the-layout.md)).
- **`to` is a list of arrival ends**, any one of which satisfies the request
  ([ADR-0007](../adr/0007-requests-name-a-set-of-arrival-ends.md)). An element is
  either `<block>.<end>`, naming the end the train enters through, or a bare
  `<block>`, which expands at load time to both of its ends and is how a
  scenario says "either way round". So `to: [dn_e, up_e]` is four arrival ends
  and `to: [yard_w.B]` is one. The list is **unordered**: the entries are
  equally acceptable and route selection decides between them, so writing a
  preferred track first has no effect.
- **`facing` is declared, then derived.** It is the run the train would make
  across `at` ([GLOSSARY.md](../../GLOSSARY.md#stock)) — `A-to-B` or `B-to-A`,
  required at placement, `A-to-B` meaning its nose is at that block's `B`
  end. In a terminal block that may be the end no connection holds. The
  train then departs by the connected end, and the scheduler turns it when
  that move is granted, so it leaves nose-first
  ([#1518](https://github.com/rails49/control/issues/1518)). Refused at load
  where it is anything but those two values, a bare end letter included.
  Routes are strict pass-throughs
  ([ADR-0001](../adr/0001-no-reversal-within-a-route.md)), so after placement
  facing follows from the routes run and only a scheduler tracks it: the
  dispatcher never reads it, and a file scenario's `from` is free to
  contradict it ([ADR-0019](../adr/0019-facing-is-scheduler-state.md)). The
  dispatcher's blindness shows in the degenerate request — a train already
  standing in an arrival block completes at its first launch attempt without
  moving, whichever end that arrival names, because there is no final transit
  to constrain and the dispatcher holds nothing to check the end against
  ([DISPATCH.md](../dispatcher/DISPATCH.md#requests)).
- **Requests go in at the start of a run, in the file's order.** A scenario
  states no submission times: the queue does the staggering, and a timetable
  released against a clock is the scheduler's own work
  ([ADR-0047](../adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).
- **`from` requires the end and takes the block optionally.** `from: yard_w.B`
  states the working the way a reader wants to see it. A chained working may
  state the block only where the file fixes one: where the previous working's
  arrival ends all name a single block the train parks there, and where they
  name several, which one is a dispatcher choice unknown when the file is
  written. Those write `from: A`, and the block is whatever the train is
  standing in.

  **A stated block is checked at load**, against the block the file leaves the
  train in — the placement for a first working, the previous working's arrival
  block for a chained one — and a disagreement is refused there rather than
  running as a silently different experiment. It has to be caught here because
  nothing downstream catches it: at run time a stated block is not a routing
  input but a hint, and the dispatcher corrects it from the route it chose
  itself ([DISPATCH.md](../dispatcher/DISPATCH.md#requests)), which is the
  working a person dragging a moving train on the panel asked for. Only the
  block is judged. Which end the train leaves by stays the file's to state
  freely, facing being scheduler discipline rather than a fact the layout
  holds ([ADR-0019](../adr/0019-facing-is-scheduler-state.md)) — the run-time
  feasibility checks remain the dispatcher's, whatever the scheduler or a file
  happens to know
  ([ADR-0028](../adr/0028-the-scheduler-knows-where-trains-stand.md)).

## Reading a layout

Two structural facts fall out of the model and surprise people:

- **A throat ladder has no track-to-track transit.** Moving from station track 2
  to track 1 is a reversing shunt, not a pass-through, so it is correctly absent.
  What *is* possible is entering a station track at one end and leaving at the
  other — that is a pass-through, and it is how a train at station-C reaches
  the yellow line.
- **A reversing loop has a signature: a path from a block end back to that same
  end.** On `reversing-loops` `line_yellow.A` reaches `station_a_2.A`, and
  leaving `station_a_2.B` returns to `line_yellow.A`. A train goes out, through
  the station, and comes back facing the other way without ever backing up. A
  single route still cannot use it — a route is a simple path, so the return
  leg would revisit `line_yellow` — so turning a train is two requests. That is consistent
  with ADR-0001 but for a subtler reason than the ADR contemplates: here it is
  the simple-path rule doing the work, not the no-reversal rule. Autoreverse
  wiring is an electrical concern of the railroad and leaves no trace in either
  document.

## The drawn railroads

| File | Shape | Role |
| --- | --- | --- |
| [`bench/layouts/reversing-loops.drawing.yaml`](../../bench/layouts/reversing-loops.drawing.yaml) | 15 blocks, 5 connections, 30 transits, 5 terminal blocks | the headline benchmark, and the bench's largest fixture; a frozen snapshot, drawn in the editor, with synthetic turnout addresses whose sharing is the part that means anything |
| [`bench/layouts/reversing-loops-v0.drawing.yaml`](../../bench/layouts/reversing-loops-v0.drawing.yaml) | 14 blocks, 4 connections, 29 transits, 5 terminal blocks | **superseded**, frozen; wrong about station-C track 3 and the west throat, kept only so ADR-0006, ADR-0012 and ADR-0029 can be re-run (#161) |
| [`bench/layouts/crossover-yard.drawing.yaml`](../../bench/layouts/crossover-yard.drawing.yaml) | 6 blocks, 3 connections, 8 transits | small, fast, drawn from real symbols throughout |

`facing-pair` and `single-track-meet` are property-test railroads and are
described in [ARCHITECTURE.md](../ARCHITECTURE.md#tests); they are small enough to
read from those descriptions.

`reversing-loops` was drawn in the editor, and that drawing is the record —
there is no second netlist it is checked against. It is a **frozen snapshot**:
a topology worth exercising, kept as the harness's fixture and tracking no
railroad, so the benchmark history compares dispatchers rather than track
(#319). Its block lengths were measured rather than assumed and stay as
recorded. No block end carries a signal address: the field is there, and an
address is typed onto a drawing from the railroad it belongs to, which is the
one place it is known
([ADR-0030](../adr/0030-the-physical-railroad-is-the-normative-binding.md)).
Its turnout addresses are **synthetic**, and only which of them are *identical*
means anything: an address shared between two symbols means one decoder throws
both, and the derivation composes the concurrency from that.

The owner's Rocrail netlist was that second record until #161. It is deleted:
the drawing already carries the addresses, and Rocrail's ganging no longer
agrees with the railroad — it puts five switches on address 20 where the
drawing puts four on `'1'` — because the layout was rewired after that file was
written. Where the two disagree the track decides
([ADR-0030](../adr/0030-the-physical-railroad-is-the-normative-binding.md)),
and keeping a stale copy invites checking the wrong one.
