# CLAUDE.md

Camera-based track occupancy detection for model railroads, with an
oriented-box object detector. UI served at https://occupancy.rails49.org.

The detector sometimes misses rolling stock or reports phantom trains. Present
nothing here as a safety interlock.

gate: pnpm install --frozen-lockfile && bin/test.sh

## Where things are

What each kind of doc holds: org [ADR-0025](https://github.com/rails49/.github/blob/main/docs/adr/0025-each-fact-has-one-owner-and-an-adr-is-written-after-its-decision-has-run.md). See `docs/agents/domain.md`.

- Commands: `README.md`.
- How the stages fit together, models, deploy: `docs/SYSTEM.md`.
- Terms: `GLOSSARY.md`. Decisions: `docs/adr/`. Requirements: `SPEC.md`.
- Before touching `lib/`, read `lib/CLAUDE.md`. Before touching `ui/`, read
  `ui/CLAUDE.md`.

## Traps

- `main` takes changes only through a rebase-merged PR that passes the `test`
  check. Start each issue on a new branch `<issue>-<slug>` from `origin/main`,
  in a worktree: this checkout stays on `main`.
  Every code change passes the gate and the `code-review` skill before its PR.
- `SPEC.md` describes the target. Where it or an ADR disagrees with the code,
  the gap is the planned migration; leave it unless the task is that
  migration.
- The `.r49` format is `@rails49/r49`'s
  (org [ADR-0022](https://github.com/rails49/.github/blob/main/docs/adr/0022-the-r49-format-is-r49s-and-each-consumer-pins-it.md)),
  and the detector is `@rails49/detector` (ADR 0019), each pinned once in
  `pnpm-workspace.yaml`'s catalog. A change to either is a release in its
  repository, then a bump PR here
  ([PINS.md](https://github.com/rails49/.github/blob/main/docs/PINS.md)).
  Where the model comes from: `docs/SYSTEM.md` § The model.
- Everything the app fetches comes from origin (ADR 0006). Import
  `onnxruntime-web/wasm`, never the package root.
- The model's files are named by their pins in `ui/modelCopy.ts`, in the shape
  rails49/.github `docs/MODELS.md` gives; Renovate moves them. The build
  downloads and checks each pinned file, and `ui/modelAssets.ts` gives the
  browser its URL. No other UI file names them (`ui/tests/modelAssets.test.ts`).
- The deploy budget in `bin/check-deploy-dir.sh` is in apparent bytes. `du`
  reports more; measure the way the script does.
- `bin/deploy.sh` needs Cloudflare credentials. Ask the user to run it.

## Agent skills

The rules every rails49 repository shares are the organisation's
[`docs/agents/`](https://github.com/rails49/.github/tree/main/docs/agents):
`issue-tracker.md`, `triage-labels.md` and `domain.md`.

- Issue tracker: GitHub Issues on rails49/occupancy, via the `gh` CLI.
- Triage labels: `needs-triage`, `needs-info`, `ready-for-agent`,
  `ready-for-human`, `wontfix`.
- Domain docs: `GLOSSARY.md`, `docs/adr/` and `SPEC.md`. What occupancy adds:
  `docs/agents/domain.md`.
