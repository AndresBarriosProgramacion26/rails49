#!/usr/bin/env bash
# @rails49/detector as it ships: packs it into <out>, installs the tarball alone
# in a clean directory, and checks what a consumer gets. The gate runs it on a
# temporary directory; the release workflow publishes the tarball it leaves in
# <out>. Expects lib/detector/dist to be built.
#
#   bin/check-package.sh <out>
set -euo pipefail
out=$(mkdir -p "$1" && cd "$1" && pwd)
cd "$(dirname "$0")/.."

work=$(mktemp -d "${TMPDIR:-/tmp}/detector-package.XXXXXX")
trap 'rm -rf "$work"' EXIT

# pnpm pack writes the catalog: versions into the packed package.json.
rm -f "$out"/*.tgz
(cd lib/detector && pnpm pack --pack-destination "$out" >/dev/null)
tarball=$(echo "$out"/*.tgz)
tar -xzf "$tarball" -C "$work"

# What the tarball holds against what its manifest says.
tar -tzf "$tarball" > "$work/files"
node - "$work/package/package.json" "$work/files" <<'JS'
const fs = require('node:fs');
const [manifestFile, listFile] = process.argv.slice(2);
const manifest = JSON.parse(fs.readFileSync(manifestFile, 'utf8'));
const files = fs.readFileSync(listFile, 'utf8').split('\n').filter(Boolean);
const fail = (message) => { console.error(`❌ ${message}`); process.exit(1); };

if (!manifest.peerDependencies?.['onnxruntime-web']) fail('onnxruntime-web is not a peer dependency');
if (manifest.dependencies?.['onnxruntime-web']) fail('onnxruntime-web is a dependency, not only a peer');

if (manifest.exports['./model']) fail('the package has a ./model entry');
const weights = files.filter((f) => /\.(ort|onnx|pt)$/.test(f));
if (weights.length) fail(`the package holds a model: ${weights.join(', ')}`);
console.log('✅ the package holds no model and no ./model entry');
JS

# Installed alone, without its peer: the root entry must load with no
# onnxruntime-web present.
clean="$work/clean"
mkdir "$clean"
echo '{"private": true}' > "$clean/package.json"
pnpm --dir "$clean" add --config.auto-install-peers=false --prefer-offline "$tarball" >/dev/null
if (cd "$clean/node_modules/@rails49/detector" && node -e "require.resolve('onnxruntime-web')" 2>/dev/null); then
  echo "❌ onnxruntime-web resolves beside the package; the root-entry check would prove nothing" >&2
  exit 1
fi
(cd "$clean" && node --input-type=module -e "const d = await import('@rails49/detector'); if (typeof d.carWidthPx !== 'function') process.exit(1);")
echo "✅ the root entry loads without onnxruntime-web"
