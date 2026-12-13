#!/bin/bash
# The gate: what CI runs and a change must pass. `uv sync --locked` fails on
# a stale lock file.
set -e

cd "$(dirname "$0")/.."

uv sync --locked --quiet
uv run --locked ruff check .
uv run --locked black --check .
uv run --locked pyright
uv run --locked pytest -q
