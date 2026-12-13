# CLAUDE.md

The detector side of [rails49/occupancy](https://github.com/rails49/occupancy):
training-data export, YOLO training, and the detector's runtime in Python for
the occupancy service.

The detector sometimes misses rolling stock or reports phantom trains. Present
nothing here as a safety interlock.

gate: pnpm install --frozen-lockfile && bin/test.sh

## Where things are

What detector adds to the domain docs: `docs/agents/domain.md`. Issues from
before the split from rails49/occupancy: `docs/agents/issue-tracker.md`.

- Commands: `README.md`.
- How the stages fit together, configuration, models: `docs/SYSTEM.md`.
- Terms: `GLOSSARY.md`. Decisions: `docs/adr/`. Requirements: `SPEC.md`.
- Before touching `lib/`, read `lib/CLAUDE.md`.
- Cases both packages read: `conformance/`.
- The UI, L1, drift and the deploy are in
  [rails49/occupancy](https://github.com/rails49/occupancy).

## Traps

- `config.json` and `lib/config/src/` are generated. Edit `config.yaml` and run
  `pnpm config:generate`. `detector.classes` is append-only (ADR 0009).
- The JSON file beside a model states its `format`. The exporter and the
  runtime each hold the value once, and `conformance/` holds the cases
  (`SPEC.md` § The JSON file beside a model).
- `@rails49/detector` and `rails49-detector` carry code only and are not
  published. A model is published as a model tag ([`docs/MODELS.md`](https://github.com/rails49/.github/blob/main/docs/MODELS.md)).
- A change to the tile layout, the resample or the car width in `lib/detector`
  is a change to `lib/detector-py` too, and to `conformance/`.
- `lib/detector/src/generated.ts` is generated too (`docs/SYSTEM.md` §
  Configuration).
- The current model trains on the ceiling captures in `rails49/r49`'s
  `archives/iot49/`, less the images on r49's held-out list,
  `archives/held-out.txt`. No number from these images predicts accuracy
  (`SPEC.md` § Accuracy). There is
  no automated model gate, and no substitute for one (ADR 0007).
