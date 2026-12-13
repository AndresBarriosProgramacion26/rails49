#!/usr/bin/env bash
#
# The pull requests merged between two releases, for the notes of a release
# that is marked as a full release.
#
#     scripts/changes.sh 2026.11.11 2026.11.12
#
# Each release is a tag on one commit of rails49/rails49. Prints one
# "rails49/rails49#<number> <title>" line per pull request that merged a
# commit between the two tags.
set -euo pipefail

from=$1
to=$2
gh api "repos/rails49/rails49/compare/$from...$to" --paginate --jq '.commits[].sha' |
  while read -r sha; do
    gh api "repos/rails49/rails49/commits/$sha/pulls" \
      --jq '.[] | "rails49/rails49#\(.number) \(.title)"'
  done | awk '!seen[$0]++'
