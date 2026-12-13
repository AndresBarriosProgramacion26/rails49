# rails49

One repository, one top-level folder for each program or site: `control`,
`dccex`, `installation`, `look`, `testing`, `occupancy`, `occupancy-service`,
`detector`, `classifier`, `rails49.org`, `jmri`. [README.md](README.md) says
what each is. A folder's own `CLAUDE.md` holds its rules; this file holds the
rules every folder shares. Read the folder's before working in it.

## The gate

- Each folder's gate is the `gate:` line of its `CLAUDE.md`, or
  `scripts/check.sh` where there is none.
- The root gate is `python3 scripts/gate.py`. It runs the root tests, then the
  gate of each folder the branch changed and of each folder that takes it
  ([`allowed-imports.toml`](allowed-imports.toml) lists who takes whom).
  `python3 scripts/gate.py --folder <folder>` runs one folder's.
- CI runs the same command. Its one required check is `gate`.
- `scripts/install-hooks.sh` installs the hooks: no commit on `main`, the root
  gate before a push.
- A change passes its gate and a code review before its pull request.

## Landing work

- `main` moves only by pull request with `gate` green, and history is linear.
  This holds for everyone.
- Work on a branch in a worktree, `<issue>-<slug>`, from `origin/main`. The
  checkout stays on `main`.
- Commit in reviewable steps that name the issue. A mechanical move is a
  commit of its own.
- Merge with `gh pr merge --auto --rebase`, or with the script the folder's
  `CLAUDE.md` names.

## Issues and docs

- Issues, specs and tickets are in `rails49/rails49`, each with the label of
  its folder. Triage labels: `needs-triage`, `needs-info`, `ready-for-agent`,
  `ready-for-human`, `wontfix`. Commands and conventions:
  [`docs/agents/issue-tracker.md`](docs/agents/issue-tracker.md),
  [`docs/agents/triage-labels.md`](docs/agents/triage-labels.md).
- Domain docs: [`GLOSSARY.md`](GLOSSARY.md) and [`docs/adr/`](docs/adr/) hold
  what more than one folder uses. A folder with terms or decisions of its own
  keeps its own `GLOSSARY.md` and `docs/adr/`; the glossary map in the root
  glossary lists them. Use the glossary's words.
  [`docs/agents/domain.md`](docs/agents/domain.md).
- What each kind of doc holds, which decision gets an ADR and when it is
  written:
  [ADR-0025](docs/adr/0025-each-fact-has-one-owner-and-an-adr-is-written-after-its-decision-has-run.md).
  An accepted ADR does not change.
- A `SPEC.md` describes the target. Where it or an ADR disagrees with the
  code, the gap is the planned migration. Leave it unless the task is that
  migration.
- How a program behaves when something fails while trains run:
  [`docs/OPERATING.md`](docs/OPERATING.md).
- Every UI follows look's [`docs/LOOK.md`](look/docs/LOOK.md)
  ([ADR-0016](docs/adr/0016-the-chrome-comes-from-look.md)). A UI piece that
  reads no bus, no store and no control word belongs in `look`.

## Pins and models

- A folder takes a sibling by path. The pins are the r49 format
  (`r49.toml`) and the models: [`docs/PINS.md`](docs/PINS.md),
  [`docs/MODELS.md`](docs/MODELS.md).
- A format change that needs consumer changes moves the r49 pin in the pull
  request that carries those changes.

## Alpha

All rails49 software is alpha. Write each change for the current release.
Whoever runs an older box, store, browser or config updates it or starts
fresh. A change carries no migration, upgrade note, compatibility path or
fallback for an older format. A format or feature that changes is replaced,
and the old one is deleted.

## Writing

- Plain English, short declarative sentences, ordinary words. No emphasis
  words, no bold for emphasis.
- Examples and tests use `example.org`, the hostname `box` and addresses in
  `192.0.2.0/24`. No file, commit or issue names a person's own machine,
  account or domain.
