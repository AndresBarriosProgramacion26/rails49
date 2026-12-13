#!/usr/bin/env bash
#
# The gate: everything that has to be green before work lands. One exit code,
# so a verdict never rests on remembering which six commands to run.
#
#   ruff, black    style, over src and tests
#   pyright        strict, over src and tests
#   pytest         the Python suite, one worker per CPU, but for the tests
#                  that read GitHub: the `daily` workflow runs those
#   tsc, vitest    the ui, which carries its own toolchain
#   vite           the ui's production build
#   look-check     the ui styles none of look's chrome
#
# Every check runs even after one has failed, and the failures are named again
# at the end. Stopping at the first red would report one broken thing per
# invocation — the wrong shape for anyone, agent or human, handed the output
# and asked to fix what they broke.
#
#   scripts/check.sh --fast    every check but pytest: seconds, not minutes
#   scripts/check.sh --pytest  pytest alone
#
# With PYTEST_PART=k/n set, pytest runs part k of n of the suite
# (tests/part.py). CI runs the gate with part 1/2 and `--pytest` with 2/2.

set -uo pipefail

FAST=0
[ "${1:-}" = --fast ] && FAST=1

PYTEST=(uv run pytest -q -n auto -m "not github")

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"

[ "${1:-}" = --pytest ] && exec "${PYTEST[@]}"

# Accumulated as a string rather than an array: macOS ships bash 3.2, where an
# empty array under `set -u` is itself an error.
failed=""

run() {
  local what=$1
  shift
  printf '\n=== %s ===\n' "$what"
  "$@" || failed="$failed $what"
}

# Every run installs, so tsc and look-check see look as it is (the root
# docs/PINS.md, A sibling folder).
run "ui install" pnpm --dir ui install --frozen-lockfile
run ruff uv run ruff check .
run black uv run black --check .
run pyright uv run pyright
[ "$FAST" = 1 ] || run pytest "${PYTEST[@]}"
# pnpm verifies node_modules against the lockfile before running a script and,
# without a TTY, aborts rather than replace it. That happens whenever this tree
# is mounted into a container while node_modules holds the host's binaries.
# Both scripts are one binary each, so call them and leave node_modules to the
# install above.
run tsc ui/node_modules/.bin/tsc -p ui/tsconfig.json --noEmit
run vitest ui/node_modules/.bin/vitest run --root ui
run vite ui/node_modules/.bin/vite build ui --logLevel warn
run look-check ui/node_modules/.bin/look-check ui/src ui/index.html

if [ -z "$failed" ]; then
  printf '\ngreen\n'
  exit 0
fi

printf '\nred:%s\n' "$failed"
exit 1
