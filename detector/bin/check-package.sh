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

if (Object.keys(manifest.exports).join() !== '.') fail(`the package has entries besides its root: ${Object.keys(manifest.exports).join(', ')}`);
const deps = { ...manifest.dependencies, ...manifest.peerDependencies, ...manifest.optionalDependencies };
const runtimes = Object.keys(deps).filter((name) => name.startsWith('onnxruntime'));
if (runtimes.length) fail(`the package depends on ${runtimes.join(', ')}`);
const weights = files.filter((f) => /\.(ort|onnx|pt)$/.test(f));
if (weights.length) fail(`the package holds a model: ${weights.join(', ')}`);
const dir = require('node:path').dirname(manifestFile);
const ortCode = files
  .filter((f) => f.endsWith('.js'))
  .filter((f) => fs.readFileSync(require('node:path').join(dir, '..', f), 'utf8').includes('onnxruntime'));
if (ortCode.length) fail(`the package imports an ONNX runtime: ${ortCode.join(', ')}`);
console.log('✅ the package holds no model, no ONNX runtime code and no entry besides its root');
JS

# Installed alone, the root entry loads.
clean="$work/clean"
mkdir "$clean"
echo '{"private": true}' > "$clean/package.json"
pnpm --dir "$clean" add --prefer-offline "$tarball" >/dev/null
(cd "$clean" && node --input-type=module -e "const d = await import('@rails49/detector'); if (typeof d.carWidthPx !== 'function') process.exit(1);")
echo "✅ the root entry loads"
