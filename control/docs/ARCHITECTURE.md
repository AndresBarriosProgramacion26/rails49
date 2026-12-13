# Architecture

How the repository is organized and how it is tested. The contracts *between*
apps — the bus, the event inventory and time in [BUS.md](BUS.md), the asset
store and the footprints in [SYSTEM.md](SYSTEM.md) — are those pages' and are
not repeated here. Each app's internals are its own page: the dispatcher's are
[dispatcher/INTERNALS.md](dispatcher/INTERNALS.md), the metrics derivations
[bench/METRICS.md](bench/METRICS.md). Terminology follows
[GLOSSARY.md](../GLOSSARY.md).

## Apps

An **app** is a unit that will run as its own container
([ADR-0013](adr/0013-apps-are-deployment-units.md)). Today there are eight in
Python — store, scheduler, dispatcher, simulator, layout, camera,
recorder, curves — and
one in the browser: `ui/`, which is **one** app, one page holding
one loaded railroad and a list of views of it
([ADR-0038](adr/0038-the-ui-is-one-app-with-views-of-one-railroad.md)).

`layout` is the physical binding of the layout interface, and the core app the
hardware hangs under
([ADR-0043](adr/0043-the-layout-interface-is-a-core-app-and-hardware-hangs-under-it-by-address.md),
docs/layout/README.md). The `simulator` is the other binding of the same
contract and neither knows about the other, so a run has one of them: a
railroad with steel on it runs `layout`, a box with no hardware runs the
`simulator` container in its place, and the bench harness assembles the
simulator inside one process.

A **translator** hangs under `layout`: it subscribes to the device
vocabulary, turns it into one hardware system's own language, and publishes
back what that system observes and its own link. Zero, one or more of them
run, per what is wired, and each recognises its own addresses so no ownership
table exists anywhere (ADR-0043).

**None of them is an app of this repository.** The first was `dccex`, over the
2560 the command station's USB device is mirrored on; the mirror left with
#567 and the translator with #587, and both are
[`rails49/dccex`](https://github.com/rails49/dccex)
([its ADR-0014](https://github.com/rails49/dccex/blob/main/docs/adr/0014-the-translator-is-on-the-bus-through-controls-package.md)).
That repository depends on this one as a package, for `tc49.lib.bus`,
`tc49.lib.mqtt`, `tc49.lib.clock` and `tc49.lib.inventory` and nothing else
([ADR-0075](adr/0075-another-repository-uses-the-bus-binding-the-inventory-and-three-deploy-names.md)):
a translator meets these apps on the bus and over the store's face, on the
terms every app meets them on. Every translator after it is on those
terms: a repository of its own, never a package added here.

Apps import `tc49.lib` and themselves, **never each other**. They meet only
over the event bus and the asset store's CRUD contract, so each one can be
read, tested and eventually deployed without the others.

[BUS.md](BUS.md) and [SYSTEM.md](SYSTEM.md) are the normative definition of
those contracts; `lib/bus.py` and `lib/mqtt.py` are the bus's Python binding,
and `lib/documents.py` the store's. A TypeScript UI gets a sibling language
binding of the same spec
([ADR-0014](adr/0014-python-apps-typescript-ui.md)), so nothing an app depends
on is defined only in Python. `BUS.md` says what such a binding implements and
what it does not. `lib/payload.py` is not part of the binding: it is this
repository's own defensive reading, organised by which app reads which frame,
so none of it carries over to another language.

### Bindings

A **binding** is one implementation of a contract that [BUS.md](BUS.md) or
[SYSTEM.md](SYSTEM.md) defines. The contract is the authority, and replacing a
binding changes no app.

- A **language binding** is one per language, and all of them stay. Siblings can drift, so they answer to a schema of the contract that a
  test checks, not to prose or to each other
  ([ADR-0014](adr/0014-python-apps-typescript-ui.md)).
- A **layout binding** is a binding of the layout interface, one per thing
  that can run the track. The physical railroad is the normative one
  ([GOALS.md](GOALS.md#approach)).

`src/tc49/bench/` is not an app. It is the research harness, and the only code
that wires apps together. Top-level `bench/` is the fixture data it roots
itself at, and is not code at all.

`src/tc49/stop_test/` is not an app either. It is a program a maintainer runs,
`uv run stop-test`, a client of the broker that imports `lib` only
([rails49/.github#90](https://github.com/rails49/.github/issues/90)).

## Package layout

```
src/tc49/
  lib/          the Python binding of BUS.md's and SYSTEM.md's contracts
    bus.py        the bus every app is handed — the interface, and the
                  in-process binding of it: queued FIFO, run-to-completion,
                  prefix-filter subscriptions (BUS.md#the-bus)
    mqtt.py       the other binding, over an MQTT broker — retained state
                  topics, a wall-time stamp, the network thread queueing and
                  `drain()` delivering (ADR-0059), and a saved copy of
                  `state/allocation` and `state/facing` (#1586)
    origin.py     is_own_page — whether a browser request came from the
                  page the server is part of, read by the store's HTTP face
                  (ADR-0057)
    layout.py     Layout — blocks, connections, transits, conflict matrix
                  (expanded from `concurrent` by inversion), derived
                  terminal blocks
    roster.py     Model, Car, Train, Roster — a railroad's stock and the
                  installation's models (ADR-0045)
    stock.py      the validator that reads the roster and the catalogue into
                  those, beside the types because an app in its own process
                  reads a roster too and has no store to import
    makes.py      Make — a decoder make's file, its reader, and which make a
                  decoder's CVs fit
    decoder_makes/  one YAML file per decoder make
    top_speed.py  the top-speed CV that brings a decoder to a target speed
    documents.py  Documents — the layout, the roster and the catalogue read
                  off the store's HTTP face by name, retried while the store
                  is not up (ADR-0059 decision 5), and the railroad the store
                  records as loaded, read and recorded (`/loaded`, ADR-0072)
    scenario.py   Scenario, TrainSpec, RequestSpec — the harness's own
                  document, which no app reads (#171)
    timetable.py  Timetable, TrainStart, Entry — a railroad's timetable
                  document, its shape check and its order by time from the
                  start, read by the store and the scheduler (#1345)
    inventory.py  the event inventory's leaf fields
    cv_request.py CvRequest, CvAnswer — a CV request and its answer on the
                  bus: the three topics, their readers and the 15 s an
                  asker waits
    decoder_setup.py DecoderWanted, SetupRow, ListedMake — the request and
                  the two rows of decoder setup on the bus, and their
                  readers
    following.py  follow() — what one sensor reading says about a move
                  whose readings are still expected: tail out, head in,
                  whole train in, at the far sensor. The dispatcher and
                  `layout` both take the facts from it
    invariants.py INVARIANTS — what the ADRs say the bus shows, one function
                  per rule over the retained values; HISTORY_INVARIANTS over a
                  Record of the messages too; checked in tests only (ADR-0096)
    trace.py      the trace tap — canonical JSONL serialization, read/write

  store/        store.py    AssetStore — CRUD contract, YAML binding,
                            validate at get
                drawing.py  Drawing — the authored schematic and the
                            derivation of a layout from it (store/DRAWING.md)
                yamlfile.py save — writing a document back without
                            disturbing what is already in the file, which is
                            mostly comments (ADR-0018)
                server.py   the store's HTTP face: list, read a drawing
                            document, write one, and review one — red pins,
                            junctions, joints, the layout and why it is that
                            (ui/EDITOR.md); and the derived layout an app in
                            its own process reads (ADR-0059 decision 5)
                symbols.py  render() — the symbol library as the TypeScript
                            the editor draws against
                root.py     store_root() — where an installation's own
                            documents are: `~/tc49/`, or `--store`/
                            `TC49_STORE` (store/LAYOUT.md, #320)
                backup.py   Backup — git over that root, driven and not
                            owned: a commit coalesced on idle, a push on its
                            own timer, a restore refused over a dirty tree
                            (store/BACKUP.md, ADR-0053)
  scheduler/    scheduler.py  Scheduler — composes gestures into requests
                              and submits the scenario's requests whole at
                              the start of a run, mechanical arrival-end
                              expansion, deterministic ids, exhausted state
                              topic; records, loads and starts a timetable
                              and releases its entries as `release.py` says
                release.py    the timetable's release rule — the loaded
                              timetable's state, a value, and what is due
                              next; no bus, no store and no clock (#1351)
                keeping.py    Timetables, Kept — the store client the
                              scheduler keeps timetables through, its writes
                              on a thread of their own (#1352)
                __main__.py   `python -m tc49.scheduler --broker … --store
                              … [--saved …]`, the command line a container
                              runs: the railroad's documents off the store,
                              the broker, this app's own rows, then a loop
                              that takes each message as it arrives, until
                              a signal (ADR-0059)
  dispatcher/   dispatch.py   Dispatcher — admission, queue, grant sweep,
                              align; it holds the current lock table and
                              publishes what a transition returns
                table.py      Table — the lock table, the questions asked
                              of it and the transitions that change it; no
                              bus work (dispatcher/INTERNALS.md)
                locking.py    LockingStrategy, FullRoute, Incremental
                routing.py    candidates(layout, origin, depart_end,
                              arrivals, train_length, k) — k-shortest over
                              every arrival end merged, DISPATCH.md's
                              ordering
                safety.py     safe()
                __main__.py   `python -m tc49.dispatcher --broker … --store
                              … [--saved …]`, the command line a container
                              runs: the railroad's layout and roster off the
                              store, the broker, the picture the last process
                              left, then a loop that takes each
                              message as it arrives, until a signal
                              (ADR-0059)
  simulator/    sim.py        Simulator — the second layout interface binding:
                              a discrete-event engine that schedules each
                              accepted move's sensors on fixed delays, owns
                              the run clock, pacing and termination
                __main__.py   `python -m tc49.simulator --broker … --store
                              …`, the command line a box with no
                              hardware runs in place of `layout`'s: the
                              railroad's drawing off the store, the broker,
                              then the live loop this app already owns, which
                              ends on a signal (ADR-0030, ADR-0059)
  layout/       interface.py  LayoutInterface — the physical layout
                              interface: align before move, the near-end
                              check, nothing while the rails are dead, the
                              device vocabulary out, each sensor's level
                              settled and passed on, and
                              the traction write, whose sign is the train's
                              facing and leading end composed with each car's
                              orientation (docs/layout/README.md)
                set_transits.py
                              SetTransits — which transits are set, the
                              list on `state/set`, from each `align`, each
                              point write and each point's report
                __main__.py   `python -m tc49.layout --broker … --store …
                              [--saved …]`, the command line a container
                              runs: the
                              railroad's layout and roster off the store,
                              the broker, the traction rows the last process
                              left, then a loop that advances the clock,
                              settles, drains and waits for a message or
                              the next count coming due, until a signal
                              (ADR-0059)

  camera/       stream.py     Cameras — one connection per camera car's
                              camera, its MJPEG read a part at a time and the
                              newest frame handed to every reader, closed
                              10 s after the last one leaves (ADR-0082)
                face.py       Face — `GET /picture/<railroad>/<train>`, the
                              train's camera off the store's roster on every
                              request, relayed as MJPEG
                __main__.py   `python -m tc49.camera --store … [--host …]
                              [--port …]`, the command line a container runs:
                              no broker, this app being on no bus; ends on a
                              signal
  recorder/     journal.py    Journal — one JSON line per message, as it came,
                              trimmed to the newest 40 MB past 50 MB
                __main__.py   `python -m tc49.recorder --broker … --out …`:
                              every message under `tc49/#` to the file;
                              publishes nothing
                trip.py       `python -m tc49.recorder.trip <file>`: the
                              messages, points and trains in the seconds
                              before a district trip (#1418)
  curves/       fit.py        fitted — a speed curve from a decoder's
                              measurements, both ways in one
                curves.py     Curves — a row per locomotive, fitted again
                              from the store's answer to each timed pass
                steps.py      setup, read, adjust — what a decoder action
                              asks, one CV request at a time
                actions.py    Actions — runs one decoder action at a time
                              over CV requests and says how it stands
                __main__.py   `python -m tc49.curves --broker … --store …`:
                              follows the railroad row, clears its rows at
                              every rebuild and its setup rows as it starts
  bench/        runner.py   assemble the apps on one bus and run a scenario
                            to quiescence — the one wiring, shared by the
                            CLI and the tests
                replay.py   Replay — a scenario played onto a live run as
                            the gestures a person would make (#171)
                detector.py HandFed — a person's typed readings published as
                            the sensor reports a detector would publish (#315,
                            #1147), and `serve`, the same keyboard as a client
                            of the broker: `tc49 readings` (ADR-0059, #379)
                cli.py      `tc49 bench <scenario>`; `tc49 sweep` takes no
                            arguments — the grid of BENCHMARKS.md is the
                            fixed research design; `tc49 layout show`;
                            `tc49 serve` runs the store's HTTP face;
                            `tc49 readings --broker … --railroad … --store …`
                            publishes what a person types;
                            `tc49 generate` rewrites every TypeScript
                            file the UI is handed rather than keeps by hand
                sweep.py    the seeded workload generator and the fixed grid
                metrics.py  metrics(trace) -> Metrics
  stop_test/    plan.py     Plan — what one stop test does
                program.py  StopTest — drive a train between two blocks on a
                            throttle and measure each stop; refusal
                occupancy.py HttpRows — occupancy-service's POST <base>/row
                report.py   the CSV of the runs and the Markdown summary
                cli.py      `stop-test --broker … --store … --occupancy …`

ui/                         the layout editor: TypeScript, pnpm, Lit
                            (ADR-0014). Outside src/tc49/, which is Python.
                            src/symbols.generated.ts is written by
                            `tc49 generate` from store/drawing.py's symbol
                            library, and src/rejection.generated.ts from
                            lib/rejection.py's reason set; a test asserts
                            each is current
              src/model/    the document, the geometry, the editing session,
                            connection naming, the store client and the
                            broker session — no DOM,
                            and what the Vitest tests target
              src/render/   the artwork, hand-written per kind
              src/ui/       the Lit components: shell, palette, canvas,
                            netlist, properties, menu
              test/         the Vitest tests

bench/                      the harness's inputs, the store `tc49 bench`,
                            `tc49 sweep` and `tc49 layout show` root
                            themselves at. The store server reads an
                            installation's own store instead (#320)
  layouts/                  <layout>.drawing.yaml — the drawn railroads,
                            the only committed topology; the store derives
                            each layout from its drawing
                            <layout>.roster.yaml — the trains it owns
  catalogue/                <model>.yaml — what a product is
  scenarios/<layout>/       <scenario>.scenario.yaml — the harness's placement
                            and request lists
benchmarks/expected/        <name>.json — golden numbers, asserted in pytest
out/                        sweep JSONL, gitignored
```

Each app package's `__init__.py` names its public entry point, so `runner.py`
imports from the app rather than from a module inside it. Tests that exercise
an app's internals import those by module, which is what makes the difference
visible.

The document types live in `lib/`, not in the store, because the scheduler,
dispatcher and simulator all read them. The store owns the binding and the
validator that produce them, not the types themselves.

Routing sits outside `Layout` so that `Layout` stays a data structure rather
than growing a policy. The [layout-format
prototype](https://github.com/rails49/control/tree/prototype/layout-format/prototype/layout-format)
had `route()` as a method, which was right for a throwaway and wrong here:
route choice is a pluggable policy per #3, and the layout should not know
about it. That is also why `routing.py` belongs to the dispatcher while
`layout.py` is shared.

## Documentation layout

`docs/` follows the same split. The top level is what is true of the repo or
of the system as a whole; an app's implementation details go in a subfolder
named for its package in `src/tc49/`.

```
docs/
  GOALS.md         assets and the operations on them
  SYSTEM.md        the apps, the store's contract, the footprints, the trace
  BUS.md           the bus contract: topics, payloads, time, device vocabulary
  ARCHITECTURE.md  this page: repo organization and tests
  OWNER.md         the owner's guide: jobs that take more than one view
  adr/             every decision, one numbered sequence
  dispatcher/      DISPATCH.md  SAFETY.md  INTERNALS.md
  store/           LAYOUT.md  DRAWING.md
  bench/           BENCHMARKS.md  METRICS.md
  ui/              EDITOR.md  PANEL.md  THROTTLE.md — a page per view
  layout/          README.md
  agents/          how agent skills should consume this repo
  research/        background reading
```

An app gets a folder when it has internals worth writing down. `scheduler`
and `simulator` have none: their whole behaviour is their footprint
in [SYSTEM.md](SYSTEM.md#component-footprints), and an empty folder would
suggest otherwise. `layout` has one because it is a second binding of a
footprint the simulator also implements, and what each does with the same
commands is its own. `dccex/` was a folder here for both reasons at once, and
went with the app it was named for (#587): a translator's page is where one
hardware system's own syntax is written, which is how product names stay out
of the normative documents, and that page is
[`rails49/dccex`](https://github.com/rails49/dccex)'s now.

**ADRs are not split by app.** They stay one numbered sequence in `adr/`,
because the numbering is a chronological record rather than a filing system,
and several ADRs decide contracts *between* apps and so have no single app to
live in. Each spec page links the ADRs that bind it.

## Tests

`tests/` mirrors `src/tc49/`: one package per app, plus `system/` for the
tests that drive the real assembly over the bus, with `harness.py`,
`interleaving.py` — an in-process bus that delivers in any order a broker
may — `brokers.py` — the bus over a real broker, for the apps that come up
against one — `apps.py` — the apps as processes, for the suites that start
what a compose service starts — `invariants.py` — the check of
`tc49.lib.invariants` over an assembly's bus — and `generate.py` shared at the
top. The broker itself and the port it listens on come from the dev
dependency [`rails49-testing`](https://github.com/rails49/testing).

```
tests/
  harness.py  interleaving.py  invariants.py  brokers.py  apps.py
  generate.py  test_interleaving  test_invariants_check
  lib/         test_layout  test_bus  test_trace  test_invariants
               test_timetable  test_makes  test_top_speed
  store/       test_store  test_drawing  test_server  test_symbols
  scheduler/   test_scheduler  test_main  test_release  test_recording
               test_loading  test_edits  test_keeping
  dispatcher/  test_routing  test_safety  test_incremental
               test_request_list  test_main
  bench/       test_metrics  test_sweep  test_cli  test_benchmarks
               test_detector  test_readings
  simulator/   test_move  test_power  test_placement  test_pacing  test_live
               test_reading  test_cv_request  test_main
  layout/      test_align  test_move  test_aspects  test_power  test_reading
               test_occupancy  test_traction  test_mode  test_throttle
               test_railroad  test_cv_request  test_main
  camera/      test_face  test_stream  test_main
  recorder/    test_record  test_trip
  curves/      test_fit  test_curves  test_setup  test_read  test_main
               test_three_presses  test_adjust
  stop_test/   test_program  test_occupancy  test_report  test_cli
  system/      test_skeleton  test_properties  test_gestures_and_readings
               test_layout_stateful
               test_safety_conditions  test_app_boundaries  test_cold_start  test_reload
               test_timetable_on_one_bus
               test_compose
```

Every app has a test package. The two bindings of the layout interface each
have one because what they refuse — a stale command, a dead railroad — is
refused at the interface and has to be driven from there; for `layout` that
package is the whole of the app's cover, nothing assembling it, since a run has
one binding of the interface.

`test_app_boundaries` checks the import rule above by parsing each app's
modules and reading off what they import. The rule is the kind that decays
silently — one convenient import and two containers are welded together with
nothing failing — so it is checked rather than reviewed. `bench` is exempt,
being the code that assembles the apps. `stop_test` is held to it, though it
is no app.

`test_cold_start`, `test_reload` and `test_compose` keep the other half of
the same shape (ADR-0059, decision 5). The first starts each app as `python
-m tc49.<app>` in a process of its own against a real broker with no store
and no other app up, leaves it there for a few seconds, and then reads its
retained rows off a client that connects afterwards — an app that grew an
order it has to be started in passes its own suite, whose fixtures construct
everything first, and fails here. The second moves
`tc49/layout/state/railroad` to another railroad under a running app and
reads the whole retained picture back: loading a railroad is a cold start
without a restart ([ADR-0060](adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)),
so the rows of the railroad that left have to be gone rather than merely
added to, which is what a page opened afterwards would read. The third reads
`deploy/compose.yaml`: one service per app, none ordered after another, and
no service claiming a device. `tests/apps.py` is what all
three start their processes with.

pytest, with Hypothesis for the deadlock hunt. **All five properties drive
the real assembly over the in-process bus**: each generated case wires
scheduler, dispatcher and simulator together and interacts only by
publishing and observing events, so the bus contract itself gets thousands
of adversarial runs for free. The single-threaded, no-I/O bus keeps
Hypothesis throughput acceptable.

The generator produces **train placements and request sequences over a fixed
library of drawn railroads** — deadlock is a property of request
interleaving, not of exotic topology, so that is where the search pressure
belongs. Arrival-end *sets* are part of what it draws, and they shrink toward
singletons, so a counterexample reduces to the tightest request that still
deadlocks. The library is chosen to be adversarial:

- `facing-pair` — two facing blocks with no other connection, DISPATCH.md's
  minimal deadlock.
- `single-track-meet` — a passing loop that forces meet-pass decisions, at
  [`bench/layouts/single-track-meet.drawing.yaml`](../bench/layouts/single-track-meet.drawing.yaml).
- `crossover-yard` — the double crossover of `image.png`, exercising partial
  transit concurrency; already drawn, at
  [`bench/layouts/crossover-yard.drawing.yaml`](../bench/layouts/crossover-yard.drawing.yaml).

Five properties:

1. **Safety invariant** — every reachable state satisfies `safe()`. The bus
   drives, the assertion peeks: the test holds the dispatcher it
   constructed, and after each grant event re-evaluates the library `safe()`
   on the dispatcher's live state. Local, so it fails at the grant that
   broke it rather than at the deadlock much later — and it duplicates no
   dispatcher bookkeeping in test code and puts no committed-routes-on-the-
   wire requirement on the event inventory.
2. **Quiescence oracle** — a quiesced run with pending requests is always
   attributable to a permanent obstacle, never to a circular wait
   ([SAFETY.md](dispatcher/SAFETY.md)). Anything else is a policy bug.
3. **Differential against the baseline** — the same harness run twice with the
   locking strategy swapped, so the baseline gets the same oracle the research
   core does: both quiesce, and whatever either leaves behind is a permanent
   obstacle rather than a wedge.

   This property was first stated as "`Incremental` completes every request set
   `FullRoute` completes, in no more boundaries", and **that is false** — the
   suite found it out, which is what the suite is for. Every form of the dominance
   claim falls to adversarial search: the completed sets can be incomparable,
   the counts can favour either side, and even when both strategies complete
   exactly the same set `Incremental` can be slower. The shrunk counterexample
   is committed as
   [`crossover-yard/route-blindness`](../bench/scenarios/crossover-yard/route-blindness.scenario.yaml)
   and asserted exactly in `tests/dispatcher/test_incremental.py`: two trains,
   no idle obstacle, no starvation, and `FullRoute` a transit faster (a
   boundary, in the units of the day).

   The mechanism was that locking a whole route up front is not merely
   conservative but **informative**, and route selection is what consumes the
   information. `FullRoute` locked the first train's whole route, so the second
   train's launch found its lexicographically-first candidate blocked and fell
   through to a candidate on the other line. `Incremental` locked only the
   first increment, so that candidate still looked clear, both trains committed
   to the same line, and one waited. Congestion-aware costing (#33) closed the
   gap: committed routes now enter the route ordering directly
   ([DISPATCH.md](dispatcher/DISPATCH.md#route-selection)), so both strategies
   steer the second train to the other line and finish the scenario together,
   asserted in `test_incremental.py`, with the scenario kept as the regression
   fixture. The dominance claim itself stays withdrawn: nothing here was a
   safety defect — both strategies stay deadlock-free — and the throughput
   claim belongs to the measured benchmark workloads, not to arbitrary ones.
4. **Determinism** — each scenario runs twice in one test and the two trace
   byte streams are asserted identical in memory, guarding the tie-break,
   grant-order, and canonical-serialization promises. No trace files are
   committed: the committed goldens are the metrics numbers in
   `benchmarks/expected/` plus scenario YAML fixtures, so the event
   inventory can evolve without fixture churn.

   **This one is a property of the bindings rather than of the system.** It
   needs the simulator's deterministic beat and the in-process bus's queued
   FIFO, and it could not hold on a physical railroad, where the cadence comes
   from a clock and sensor arrival order is unspecified. Properties 1–3 survive
   that change of binding and this one does not, which a hardware effort should
   know before reading the suite
   ([ADR-0030](adr/0030-the-physical-railroad-is-the-normative-binding.md)).
   What does survive is what determinism is testing for: that a run is a pure
   function of its inputs — fixed transit delays, no RNG, one delivery order —
   and that arrival order picks only among grants that were all safe
   ([ADR-0047](adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).
5. **Any order MQTT delivers** — properties 1–4 run on the in-process bus,
   which delivers from one queue, each message to every subscriber before
   the next. Over a broker each app is a process of its own, and
   [BUS.md](BUS.md) ("Order from one publisher") promises order only for
   what one writer sends on one topic: none between two writers, none
   between two topics, and one message's copies to different subscribers
   arrive independently. `tests/interleaving.py`'s `InterleavingBus` keeps
   exactly that order — one FIFO queue per channel, a channel being
   (publisher, topic, subscriber), where the publisher is the app whose
   handler is running when it publishes, `outside` for a fired event or a
   gesture and `retained` for a value handed to a late subscriber — and
   Hypothesis draws which channel's head goes next. Under `Incremental` the
   lock table's rules and `safe()` hold after every message the dispatcher is
   handed, read in the bus's `after` hook so a grant is checked on the state
   it left, and quiescence is still a permanent obstacle.
   The channels are offered oldest head first and a drawn 0 is the oldest,
   so a counterexample shrinks to the fewest messages out of order.

`test_gestures_and_readings` draws what the five properties do not: a
person's gestures, and detector readings no train caused, at any moment of a
live run. It is a Hypothesis state machine over `assemble_live` with a drawn
case's trains standing, and each step is one of a drag, a cancel, a reorder, a
point thrown, a power press, a placement, a dropout under a standing train, a
reading in any block (#1154), or one turn of the live loop; ids are drawn
from those the scheduler minted plus one nobody did. After every message the
bus delivers the lock table's rules hold (`broken()` is empty), and a train
granted a move has no permanent obstacle on what is left of its route. `safe()`
is not asserted here, because a reading or a placement can leave it false
([SAFETY.md](dispatcher/SAFETY.md#why-it-is-deadlock-free)). It checks only what
holds after each message, not that a request ever ends.

`test_layout_stateful` does the same with `layout` as the binding, which the
simulator's unaddressed trains never drive. It is a Hypothesis state machine
over `LayoutInterface`, the scheduler and the dispatcher (`Incremental`) on
one bus, with the railroad and roster of `tests/layout/railroad.py`,
driving `automatic`, a one-car train or two standing and the power on. The
test plays the hardware, so no translator runs. Each step is one of the
gestures above, the point drawn from the railroad's `12` and `13`; a take, a
lever, a throttle's heartbeat or a change of driving mode; a detector's level
at any end; the next reading of a train `layout` holds as crossing (its head
in, fully in, or its tail out of the block behind); a point, the supply or a
link reporting either value whatever was asked; or time passing, the
confirm time and the clear hold with it. ADR-0062's drain invariant is left out there, for a
strict xfail beside it: `on` ending a drain over a link that went `down`
reads as a drain ending early. So are ADR-0079's rule that a train no
throttle holds stands in `manual` and ADR-0081's rule of a release in
`automatic`, for three more: a train placed by hand while running keeps the
speed of a move the dispatcher has ended, and letting go of a train off the
layout writes 0 to a locomotive another train is running on.

**The invariants** of `tc49/lib/invariants.py` are checked by every property
above, by `test_gestures_and_readings`, by `test_layout_stateful` and by the
two tests in `tests/layout/` that run `layout` with the real apps, through `tests/invariants.py`
([ADR-0096](adr/0096-invariants-are-stated-over-what-the-bus-shows-and-checked-in-tests.md)).
An invariant over one app's rows is asserted after every message, by a
subscriber on `#`; one over several apps' rows (`cross_app`) each time
`drain()` returns with nothing left to deliver. ADR-0026's holds only under
`Incremental`, and the check is told the strategy. The history invariants
read a `Record` of the messages as well, each sensor's settled row among them. On
the in-process bus a subscriber on `#` keeps it and checks each message
before recording it, and once more with nothing left to deliver, where a rule
that one message follows another is breached. Under `InterleavingBus` each
subscriber sees its own order, so only those over one app's topics are
checked there, on the order that app published in. The record is checked
with one message per delivery: a test delivers one input and drains before
the next. With two inputs queued at once, the answer to the first lands
behind the second, and the bus shows an order the dispatcher did not act in.
Queued inputs are tested directly, by tests that state the outcome
(`tests/system/test_readings_out_of_order_on_one_bus.py`,
`tests/system/test_gestures_and_readings.py`). A breach fails with the ADR,
the rule and what broke. The rules over `layout`'s traction rows read
an address and not a train, so the record takes a nonzero speed on a car of
a train no throttle holds, after a `move` for it, as that move's start.

**The library-core seam is pure functions only.** Direct unit tests cover
`safe()` on hand-built states, layout graph queries, route policies, and the
scheduler's arrival-end expansion. The boundary conditions closing
[SAFETY.md](dispatcher/SAFETY.md) are scenario-shaped, so they run over the bus
as committed scenario YAML — the same harness and fixture format as shrunk
Hypothesis counterexamples, which is the practical payoff of generating
requests rather than layouts: a failure is a readable scenario file, not an
unpicturable random graph.
