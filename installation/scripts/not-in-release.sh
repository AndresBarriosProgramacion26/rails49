#!/usr/bin/env bash
#
# The "Not in this release" section of a pre-release's notes: what `main` of
# rails49/r49 holds that the r49 version the release takes does not.
#
#     scripts/not-in-release.sh
#
# The version is the one `r49.toml` at the root of the checkout names. Counts
# the commits on r49's `main` since that version's tag that touch a path r49
# publishes. With none, it says so in one line. A lookup that fails is a line
# in the section, and the script exits 0: the section never stops a release.
set -uo pipefail

PINS=$(dirname "${BASH_SOURCE[0]}")/../../r49.toml
# What r49 publishes: its two packages' code. A commit that touches neither
# (docs, CI, tests, tools) leaves the published packages as they are.
PUBLISHES="packages/r49/src packages/r49-py/src"

# Prints a line naming what failed and the first line of the error.
failed() {
  echo "- $1: the lookup failed: ${2%%$'\n'*}"
}

left_out() {
  local version tag ahead shas touching count commits
  version=$(sed -n 's/^"rails49-r49" = "\(.*\)"$/\1/p' "$PINS" 2>/dev/null)
  [ -n "$version" ] || { failed r49 "r49.toml names no rails49-r49 version"; return; }
  tag=v$version
  ahead=$(gh api "repos/rails49/r49/compare/$tag...main" --paginate --jq '.commits[].sha' 2>&1) ||
    { failed r49 "$ahead"; return; }
  [ -n "$ahead" ] || return
  touching=""
  for path in $PUBLISHES; do
    shas=$(gh api "repos/rails49/r49/commits?sha=main&path=$path&per_page=100" --jq '.[].sha' 2>&1) ||
      { failed r49 "$shas"; return; }
    touching+="$shas"$'\n'
  done
  count=$(grep -Fxf <(echo "$ahead") <<<"$touching" | sort -u | wc -l | tr -d ' ')
  [ "$count" = 1 ] && commits=commit || commits=commits
  [ "$count" = 0 ] || echo "- r49: $count $commits on \`main\` since $tag, the version this release takes, change what it publishes"
}

echo "## Not in this release"
lines=$(left_out)
echo "${lines:-Nothing merged is left out.}"
