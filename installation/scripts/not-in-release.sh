#!/usr/bin/env bash
#
# The "Not in this release" section of a pre-release's notes: what is merged
# in rails49 but not carried by the release.
#
#     scripts/not-in-release.sh
#
# Lists each library whose `main` is ahead of its newest `v*` tag, and each
# open bump PR in the org, Renovate's and look's, with whether its checks
# failed. With neither, it says so in one line. A lookup that fails is a line
# in the section, and the script exits 0: the section never stops a release.
set -uo pipefail

LIBRARIES="look r49 detector classifier"
# Renovate's bump PRs, and look's: its release opens them from branch
# `look/bump`.
BUMP_PRS='fragment pr on PullRequest {
  repository { nameWithOwner } number title url
  commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }
}
query {
  renovate: search(query: "org:rails49 is:pr is:open author:app/renovate", type: ISSUE, first: 100) {
    nodes { ...pr }
  }
  look: search(query: "org:rails49 is:pr is:open head:look/bump", type: ISSUE, first: 100) {
    nodes { ...pr }
  }
}'

# Prints a line naming what failed and the first line of gh's error.
failed() {
  echo "- $1: the lookup failed: ${2%%$'\n'*}"
}

left_out() {
  for library in $LIBRARIES; do
    tags=$(gh api "repos/rails49/$library/tags" --paginate --jq '.[].name' 2>&1) ||
      { failed "$library" "$tags"; continue; }
    tag=$(grep '^v' <<<"$tags" | sort -V | tail -1)
    ahead=$(gh api "repos/rails49/$library/compare/$tag...main" --jq .ahead_by 2>&1) ||
      { failed "$library" "$ahead"; continue; }
    [ "$ahead" = 1 ] && commits=commit || commits=commits
    [ "$ahead" = 0 ] || echo "- $library: $ahead $commits on \`main\` since $tag"
  done
  # shellcheck disable=SC2016  # the $ is jq's
  prs=$(gh api graphql -f query="$BUMP_PRS" --jq '(.data.renovate.nodes + .data.look.nodes)[]
    | (.commits.nodes[0].commit.statusCheckRollup.state // "") as $state
    | "- [\(.repository.nameWithOwner)#\(.number)](\(.url)) \(.title)"
      + (if $state == "FAILURE" or $state == "ERROR" then ": its check failed" else "" end)' 2>&1) ||
    { failed "bump PRs" "$prs"; return; }
  [ -z "$prs" ] || echo "$prs"
}

echo "## Not in this release"
lines=$(left_out)
echo "${lines:-Nothing merged is left out.}"
