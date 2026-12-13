#!/usr/bin/env bash
# Write the folder the deploy uploads: site/, plus look's stylesheet and bundle
# at /look/, from look's committed build in the look folder beside this one.
# Usage: scripts/assemble.sh <new folder>
set -euo pipefail
cd "$(dirname "$0")/.."
out=$1
cp -R site "$out"
mkdir "$out/look"
cp ../look/dist/look.css ../look/dist/look.bundle.js "$out/look/"
