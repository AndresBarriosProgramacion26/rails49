# AGENTS.md

Camera-based track occupancy detection for model railroads, with an
oriented-box object detector. The occupancy service, in `service/`, takes one
archive and one camera, and publishes each sensor's occupancy. The UI, in
`ui/`, runs only as an occupancy service's page. The images and compose files
that run both on a box are in `deploy/`.

The detector sometimes misses rolling stock or reports phantom trains. Present
nothing here as a safety interlock.

gate: pnpm install --frozen-lockfile && bin/test.sh

## Where things are

What occupancy adds to the domain docs: `docs/agents/domain.md`.

- Commands: `README.md`.
- How the stages fit together, models, the page: `docs/SYSTEM.md`.
- Terms: `GLOSSARY.md`. Decisions: `docs/adr/`. Requirements: `SPEC.md`.
- The service, how to run it on a box: `service/README.md`.
- The HTTP contract for live data: `service/LIVE.md`.
- Before touching `ui/`, read `ui/AGENTS.md`.

## Traps

- The page runs no model and measures no drift. The live view shows what the
  occupancy service gives.
