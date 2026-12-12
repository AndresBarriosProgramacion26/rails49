# CLAUDE.md

The detector side of [rails49/occupancy](https://github.com/rails49/occupancy):
training-data export, YOLO training, and the detector's runtime in Python for
the occupancy service.

The detector sometimes misses rolling stock or reports phantom trains. Present
nothing here as a safety interlock.

gate: pnpm install --frozen-lockfile && bin/test.sh

## Where things are

What each kind of doc holds: org [ADR-0025](https://github.com/rails49/.github/blob/main/docs/adr/0025-each-fact-has-one-owner-and-an-adr-is-written-after-its-decision-has-run.md). See `docs/agents/domain.md`.

- Commands: `README.md`.
- How the stages fit together, configuration, models: `docs/SYSTEM.md`.
- Terms: `GLOSSARY.md`. Decisions: `docs/adr/`. Requirements: `SPEC.md`.
- Before touching `lib/`, read `lib/CLAUDE.md`.
- Cases both packages read: `conformance/`.
- The UI, L1, drift and the deploy are in
  [rails49/occupancy](https://github.com/rails49/occupancy).

## Traps

- `main` takes changes only through a rebase-merged PR that passes the `ci`
  check. Start each issue on a new branch `<issue>-<slug>` from `origin/main`,
  in a worktree: this checkout stays on `main`.
  Every code change passes the gate and the `code-review` skill before its PR.
- `SPEC.md` describes the target. Where it or an ADR disagrees with the code,
  the gap is the planned migration; leave it unless the task is that
  migration.
- The `.r49` format is `@rails49/r49`'s, pinned once in `pnpm-workspace.yaml`.
  A format change is a release in `rails49/r49`, then a bump here (org [ADR-0022](https://github.com/rails49/.github/blob/main/docs/adr/0022-the-r49-format-is-r49s-and-each-consumer-pins-it.md)).
- `config.json` and `lib/config/src/` are generated. Edit `config.yaml` and run
  `pnpm config:generate`. `detector.classes` is append-only (ADR 0009).
- The JSON file beside a model states its `format`. The exporter and the
  runtime each hold the value once, and `conformance/` holds the cases
  (`SPEC.md` § The JSON file beside a model).
- `@rails49/detector` and `rails49-detector` are published from one tag at one
  version, and carry code only. A model is published as a model tag, apart from
  that release ([`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md)).
- A change to the tile layout, the resample or the car width in `lib/detector`
  is a change to `lib/detector-py` too, and to `conformance/`.
- `lib/detector/src/generated.ts` is generated too (`docs/SYSTEM.md` §
  Configuration).
- The current model trains on the ceiling captures in `rails49/r49`'s
  `archives/iot49/`, less the images on r49's held-out list,
  `archives/held-out.txt`. No number from these images predicts accuracy
  (`SPEC.md` § Accuracy). There is
  no automated model gate, and no substitute for one (ADR 0007).

## Agent skills

The rules every rails49 repository shares are the organisation's
[`docs/agents/`](https://github.com/rails49/.github/tree/main/docs/agents):
`issue-tracker.md`, `triage-labels.md` and `domain.md`.

- Issue tracker: GitHub Issues on rails49/detector, via the `gh` CLI. Issues
  from before the split from rails49/occupancy:
  `docs/agents/issue-tracker.md`.
- Triage labels: `needs-triage`, `needs-info`, `ready-for-agent`,
  `ready-for-human`, `wontfix`.
- Domain docs: `GLOSSARY.md`, `docs/adr/` and `SPEC.md`. What detector adds:
  `docs/agents/domain.md`.
