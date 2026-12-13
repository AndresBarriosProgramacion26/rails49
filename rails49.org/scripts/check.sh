#!/usr/bin/env bash
# The gate: CI runs this on every PR.
set -euo pipefail
cd "$(dirname "$0")/.."
# The rules of the look the pages load, from the look folder beside this one.
node ../look/dist/look-check.js site

# The pages name look's files by a path of the site, never a CDN or a tag.
if grep -nE 'cdn\.jsdelivr|rails49/look[@#]' site/*.html; then
  echo "a page names look by a CDN URL or a tag" >&2
  exit 1
fi

# The folder the deploy uploads: site/ with look's built files at every path a
# page names, the same bytes as look's committed build.
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
scripts/assemble.sh "$out/upload"
diff -r -x look site "$out/upload"
paths=$(grep -ohE '"/look/[^"]+"' site/*.html | tr -d '"' | sort -u)
[ -n "$paths" ] || { echo "no page names look's files" >&2; exit 1; }
for path in $paths; do
  cmp "../look/dist/${path#/look/}" "$out/upload$path"
done
