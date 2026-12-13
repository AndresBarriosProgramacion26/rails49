# Control Model Railroad Trains

Software for scheduling, dispatching, and driving trains on a model railroad. See
[README.md](README.md) for the doc map. The research question is deadlock-free,
high-throughput dispatch ([docs/dispatcher/DISPATCH.md](docs/dispatcher/DISPATCH.md)).

[docs/GOALS.md](docs/GOALS.md) is the **end state**: the three functions —
scheduling, dispatching, driving — and how they meet.
[docs/SYSTEM.md](docs/SYSTEM.md) is what runs now, and issues are what is
next. Read GOALS.md before any design change. Where a doc and GOALS.md
disagree, GOALS.md is right and the doc is a bug.

**The physical railroad decides.** Before designing anything, say how it
behaves on the actual layout. Consider the simulator only once that has an
answer, and where the two pull apart the physical railroad wins even at cost to
the simulator. Simulation stays behind the layout interface, in the `simulator`
app, never a field, a topic or a branch in any other app
([ADR-0030](docs/adr/0030-the-physical-railroad-is-the-normative-binding.md)).

## Apps

Apps import `tc49.lib`, `bus` and themselves, never each other;
`tests/system/test_app_boundaries.py` enforces it. The `bus` folder holds the
bus, its MQTT binding, the inventory and the clock. dccex
dials three deploy names
([ADR-0075](docs/adr/0075-another-repository-uses-the-bus-binding-the-inventory-and-three-deploy-names.md));
changing one files an issue in dccex and jmri. See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

**control speaks the bus language only.** No command station, station
protocol or translator is named in its code, docs or ADRs. It holds none of a
station's syntax and imports nothing from a translator; the root
`scripts/imports.py` fails the gate on such an import. A translator owns
its station's protocol and reads an address as a string in its own terms. The
store keeps a script as text it never reads. Existing mentions stay
(rails49/.github#83).

## Landing work

`scripts/check.sh` is the gate; `--fast` skips pytest, the one slow check. Land with
`scripts/land.sh --title … --body "Closes #<n> …"` run in the background: it
pushes, opens the PR, rebase-merges it once `gate` is green and deletes the
branch. Rebase merge keeps the history linear. Once it prints `merged:`,
remove the worktree with `ExitWorktree` (`action: remove`,
`discard_changes: true`): `land.sh` leaves it at `origin/main`, ahead of this
checkout's `main`, so its commits look unmerged and quitting would ask about
it.

## Agent docs

- Every issue is implementation (one component, title `<component>: …`) or
  communication (one contract element, title `bus: <topic> …` or `rest: <path>
  …`): `docs/agents/issue-tracker.md`.
- What `ready-for-agent` asserts, and why an issue does not carry it:
  `docs/agents/ready-for-agent.md`.
- What control adds to the domain docs: `docs/agents/domain.md`.
