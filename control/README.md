# Control Model Railroad Trains

Software for scheduling, dispatching, and driving trains on a model railroad.

**Status: alpha.** Interfaces, topics, and file formats change without notice,
and nothing here runs on a layout other than the author's yet. Published to
share the design, not to be installed. [MIT licensed](LICENSE).

This repo (eventually) implements the features described in the docs:

- [Goals](docs/GOALS.md) — the end state: assets (tracks, blocks, connections,
  stock) and the three operations performed on them — scheduling, dispatching,
  driving.
- [System](docs/SYSTEM.md) — the apps: the asset store's contract, each
  component's footprint, and the trace.
- [Bus](docs/BUS.md) — the bus contract: what it promises, every topic and
  payload, time, and the device vocabulary the hardware speaks.
- [Architecture](docs/ARCHITECTURE.md) — how the repository is organized and
  how it is tested.
- [Glossary](GLOSSARY.md) — canonical terms; decisions in [docs/adr](docs/adr).
- [Deploy](docs/DEPLOY.md) — what a box runs: the containers, the two files
  they are started against, and the routers they declare for the
  installation's door, living in [deploy/](deploy).
- [Sensors](docs/SENSORS.md) — how a layout owner publishes the readings of
  detectors of their own.
- [Owner's guide](docs/OWNER.md) — jobs that take more than one view, in
  order: decoder setup.

Each app's implementation details live beside it:

- [Dispatcher](docs/dispatcher) — [dispatch](docs/dispatcher/DISPATCH.md)
  (finding, locking, and releasing routes),
  [safety](docs/dispatcher/SAFETY.md) (why it is deadlock-free), and
  [internals](docs/dispatcher/INTERNALS.md).
- [Store](docs/store) — the [drawing format and
  derivation](docs/store/DRAWING.md), the only committed topology, and the
  [derived layout, the roster and the harness's scenario
  file](docs/store/LAYOUT.md) it feeds, and [backing a store
  up](docs/store/BACKUP.md) with git; the drawn railroads and their rosters
  live in [bench/layouts/](bench/layouts) and the harness's scenarios in
  [bench/scenarios/](bench/scenarios).
- [Bench](docs/bench) — the [benchmark suite](docs/bench/BENCHMARKS.md) and
  the [metrics derivations](docs/bench/METRICS.md).
- [Layout](docs/layout) — the [layout interface as a core
  app](docs/layout/README.md): the three rules a command meets, and the device
  vocabulary the hardware hangs under. The translator between that vocabulary
  and a command station is no app of this repository's: it was until #587 and
  is [`rails49/dccex`](https://github.com/rails49/dccex) now, a client of this
  bus like any other; its page there is
  [`docs/dccex/README.md`](https://github.com/rails49/dccex/blob/main/docs/dccex/README.md).
- [UI](docs/ui) — one app with four views of the loaded railroad, the [layout
  editor](docs/ui/EDITOR.md), the [run view](docs/ui/PANEL.md), the
  [throttle](docs/ui/THROTTLE.md) a person drives a train from and the [stock
  view](docs/ui/STOCK.md) they make cars and trains in, living in [ui/](ui).

Python throughout, with `uv` for versions and environments — run things with
`uv run`. Ruff, Black and Pyright for lint, format and type-check.
