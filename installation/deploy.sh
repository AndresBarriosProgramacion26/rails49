#!/usr/bin/env bash
#
# Push this checkout to a box and bring the installation back up. A
# maintainer's convenience for the routine case, not the install path, which
# is `install.sh`.
#
# On the box it pulls, refuses a clone that is not clean, and builds the page
# and the box there under the commit it pulled. Nothing is pulled from GHCR.
# The box holds one checkout of the one repository at ~/rails49, which every
# stack's deploy shares, and the installation is built from its `installation`
# folder, so `../look` comes from the same commit. The checkout is a person's
# one-time step: `git clone https://github.com/rails49/rails49 ~/rails49`.
#
#     ./deploy.sh
#     ./deploy.sh user@host
#     RAILS49_BOX=user@host ./deploy.sh
#
# The box is the argument, else `RAILS49_BOX`, else the ssh alias `rails49`,
# which each developer maps to their own box in `~/.ssh/config`.
#
# Last, scripts/probe.sh asks every way into every UI on the box whether it
# admits the UI's own page and refuses a foreign one, from this machine, which
# has to be on the box's LAN. It prints what it found. The exit code is the
# deploy's, not the probe's.
#
# JMRI is not deployed here. It is an optional extra with a compose project of
# its own (ADR-0002), and a box that wants it says so once by hand.
set -euo pipefail

box=${1:-${RAILS49_BOX:-rails49}}

# An ssh command on a line of its own opens a session, and what came after it
# would run on this machine instead, so the whole sequence is fed to a shell
# there. A login shell, so the box's PATH is the one a person logs in to.
ssh "$box" bash -l -s <<'REMOTE'
set -euo pipefail
# The heredoc is this shell's stdin, so a prompt for a git credential would
# read the rest of the script as the answer. Fail instead.
export GIT_TERMINAL_PROMPT=0
cd ~/rails49/installation
# The page and the box are named by the commit they are built from. A clone
# with changes in it is refused before the pull and left as it was.
dirty=$(git status --porcelain)
if [ -n "$dirty" ]; then
  echo "~/rails49 is not clean, and the installation's images would be named after a" >&2
  echo "commit that is not what was built:" >&2
  echo "$dirty" >&2
  exit 1
fi
git pull
commit=$(git rev-parse HEAD)
# The box's own declaration, at the path every stack reads. Not a copy in the
# checkout: a value that lives in a checkout makes that checkout a
# prerequisite of every stack.
#
# The routers that need a box name only on a box with one: a box with no
# certificate has no 443 and no resolver, and its door would log an error for
# each at every start (#92). Quotes are compose's and not part of the name.
files=(-f compose.yaml)
domain=$(sed -n 's/^BOX_DOMAIN=//p' /etc/rails49/box.env | tr -d "\"'")
if [ -n "$domain" ]; then
  files+=(-f compose.https.yaml)
fi
# `--build` builds the page and the box here, under the commit. `up -d` then
# recreates each whose image changed. `--remove-orphans` because this stack
# holds 443: a service renamed between two versions of the file leaves a
# container bound to that port, and the one replacing it cannot start.
INSTALLATION_COMMIT=$commit \
  docker compose --env-file /etc/rails49/box.env "${files[@]}" up -d --build --remove-orphans
REMOTE

"$(dirname "$0")/scripts/probe.sh" "$box" || echo "probe: some answers were not the ones wanted, above" >&2
