#!/usr/bin/env bash
# The wheel as it ships: builds it into <out>, checks it holds no model, installs
# it alone with no extras in a clean environment, and scores a frame with a
# generated graph from outside the repository, so `import classifier` can only be
# the wheel. The gate runs it on a temporary directory; the release workflow
# publishes what it leaves in <out>.
#
#   bin/check-wheel.sh <out>
set -euo pipefail
out=$(mkdir -p "$1" && cd "$1" && pwd)
cd "$(dirname "$0")/.."
repo=$(pwd)
python=$(cat .python-version)

work=$(mktemp -d "${TMPDIR:-/tmp}/classifier-wheel.XXXXXX")
trap 'rm -rf "$work"' EXIT

rm -f "$out"/*.whl
uv build --quiet --wheel --out-dir "$out"
wheel=$(echo "$out"/*.whl)

if unzip -Z1 "$wheel" | grep -E '\.(onnx|json)$'; then
  echo "the wheel holds a model" >&2
  exit 1
fi

uv run --quiet python tests/graphs.py "$work" >/dev/null

cd "$out"
uv run --quiet --isolated --no-project --python "$python" --with "$wheel" -- \
  python -I "$repo/tests/installed_wheel.py" "$work/model.onnx"
