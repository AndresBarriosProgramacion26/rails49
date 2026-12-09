#!/usr/bin/env bash
#
# The "Not in this release" section of a pre-release's notes: what is merged
# in rails49 but not carried by the release.
#
#     scripts/not-in-release.sh
#
# Lists each library with a commit on `main` since its newest `v*` tag that
# touches a path the library publishes, and each open bump PR in the org,
# Renovate's and look's, with whether its checks failed. With neither, it says
# so in one line. A lookup that fails is a line
# in the section, and the script exits 0: the section never stops a release.
set -uo pipefail

LIBRARIES="look r49 detector classifier"
# What each library publishes: its package's code, and the model in it. A
# commit that touches none of these (docs, CI, tests, tools, training) leaves
# the published package as it is.
publishes() {
  case $1 in
    look) echo src scripts ;;
    r49) echo packages/r49/src packages/r49-py/src ;;
    detector) echo lib/detector/src lib/detector-py/src ;;
    classifier) echo src/classifier ;;
  esac
}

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
    ahead=$(gh api "repos/rails49/$library/compare/$tag...main" --paginate --jq '.commits[].sha' 2>&1) ||
      { failed "$library" "$ahead"; continue; }
    [ -n "$ahead" ] || continue
    touching=""
    for path in $(publishes "$library"); do
      shas=$(gh api "repos/rails49/$library/commits?sha=main&path=$path&per_page=100" --jq '.[].sha' 2>&1) ||
        { failed "$library" "$shas"; continue 2; }
      touching+="$shas"$'\n'
    done
    count=$(grep -Fxf <(echo "$ahead") <<<"$touching" | sort -u | wc -l | tr -d ' ')
    [ "$count" = 1 ] && commits=commit || commits=commits
    [ "$count" = 0 ] || echo "- $library: $count $commits on \`main\` since $tag change what it publishes"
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
