#!/usr/bin/env bash
# The gate: CI runs this on every PR.
set -euo pipefail
cd "$(dirname "$0")/.."

# No page names look by a CDN URL or a tag.
if grep -nE 'cdn\.jsdelivr|rails49/look[@#]' site/*.html; then
  echo "a page names look by a CDN URL or a tag" >&2
  exit 1
fi
