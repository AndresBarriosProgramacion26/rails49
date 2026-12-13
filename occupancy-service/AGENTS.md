# CLAUDE.md

A process that takes one archive and one camera, and publishes each sensor's occupancy. The plan is rails49/.github#60.

The models sometimes report a car that is not there, and sometimes miss one. Present nothing here as a safety interlock.

gate: bin/test.sh

## Where things are

- Terms: `GLOSSARY.md`. Decisions: `docs/adr/`.
- The HTTP contract for live data: `LIVE.md`.
