# rails49

One repository, one top-level folder for each program or site: `control`,
`bus`, `dccex`, `installation`, `look`, `testing`, `occupancy`, `detector`,
`classifier`, `rails49.org`, `jmri`. [README.md](README.md) says
what each is. A folder's own `AGENTS.md` holds its rules; this file holds the
rules every folder shares. Read the folder's before working in it.

## Sibling repositories

Three rails49 repositories stay separate, each cloned beside this one:

- `r49`: the r49 format and its packages. `r49.toml` pins the version this
  repository takes. At `../r49`; clone `https://github.com/rails49/r49` if
  missing.
- `CommandStation-EX`: the rails49 fork of the DCC-EX command station
  firmware. At `../CommandStation-EX`; clone
  `https://github.com/rails49/CommandStation-EX` if missing.
- `.github`: the organisation profile, nothing else. At `../.github`.

Before reading a sibling, run `git -C ../<repo> pull -q`. Read its
`AGENTS.md` before working in it.

## The gate

- Each folder's gate is the `gate:` line of its `AGENTS.md`, or
  `scripts/check.sh` where there is none.
- The root gate is `uv run scripts/gate.py`. It runs the root tests, then the
  gate of each folder the branch changed and of each folder that takes it
  ([`allowed-imports.toml`](allowed-imports.toml) lists who takes whom, and
  says what its `image_from` selects).
  `uv run scripts/gate.py --folder <folder>` runs one folder's.
- A folder gate that passed is not run again on the same files: the root gate
  and `--folder` print "passed before, not run". Every worktree shares the
  record of passes. Its hash covers files, not installed packages: after
  changing those, run with `--rerun`. The files it covers are in
  [`scripts/gate.py`](scripts/gate.py)'s docstring.
- CI runs the same command and keeps no record. Its one required check is
  `gate`.
- `scripts/install-hooks.sh` installs the hooks: no commit on `main`, the root
  gate before a push.
- A change passes its gate and a code review before its pull request.

Targets, on a development machine with 12 cores and 64 GB of memory and on a
CI runner with 4 cores:

- One folder's own gate: 90 s or less.
- The root gate before a push, for the widest change: 3 min or less.
- A pull request, from push to `gate` green: 4 min or less.

Rules:

- Nothing fails because a gate was slow. Each CI job has a timeout of about
  twice its target, and the root gate prints the seconds each folder took.
  `occupancy-service-images` has a timeout of 16 min, the other jobs 8 min.
- No gate reads GitHub or any other network service. One exception: the fetch
  of a pinned, sha256-checked model is an install step, like a package install
  from a lock file.
- A period, timeout or grace that a passing test waits out is 0.5 s or less. A
  limit on waiting for a condition, which a passing test does not reach, may be
  longer.
- No test asserts how much happened in a stretch of real time.
- Every folder's gate fails on a stale lock file.
- Run one gate at a time on one machine. Implementers under `/implement-spec`,
  each in its own worktree, are the exception.

## Coding standards

Read [`CODING_STANDARDS.md`](CODING_STANDARDS.md) before writing code.

## Landing work

- `main` moves only by pull request with `gate` green, and history is linear.
  This holds for everyone.
- Work on a branch in a worktree, `<issue>-<slug>`, from `origin/main`. The
  checkout stays on `main`.
- Commit in reviewable steps that name the issue. A mechanical move is a
  commit of its own.
- Merge with `gh pr merge --auto --rebase`, or with the script the folder's
  `AGENTS.md` names.

## Workflow

Work goes `/grill-with-docs` → `/to-spec` → `/to-tickets` →
`/implement-spec`. Only the user starts these skills, so each step ends by
naming the next one in a single line:

- after a grilling session's decisions are written down, `/to-spec`; if the
  change fits one issue, write that issue and name `/implement #<n>` instead;
- after `/to-spec` publishes the spec, `/to-tickets #<spec>`;
- after `/to-tickets` publishes the tickets, `/implement-spec #<spec>`.

Under `/implement-spec`, an implementer gets the gate green before it reports
done. The merger runs the gate on the integration branch after a merge that
had conflicts and once after the last merge. On red it runs the gate on the
earlier merges to find the one that broke it, and that ticket goes back to an
implementer.

The plugin's skills are the only procedures for working an issue or a spec.
No file in this repository defines another.

The skills come from the plugin that `.claude/settings.json` enables. Claude
Code does not download it; run
`claude plugin install mattpocock-skills@mattpocock --scope project` once per
clone.

## Issues and docs

- Issues, specs and tickets are in `rails49/rails49`, each with the label of
  its folder. Triage labels: `needs-triage`, `needs-info`, `ready-for-agent`,
  `ready-for-human`, `wontfix`, and our own `needs-grilling` and
  `needs-hardware`. Commands and conventions:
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
