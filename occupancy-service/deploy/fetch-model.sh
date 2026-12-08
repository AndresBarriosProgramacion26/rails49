#!/bin/sh
# fetch-model.sh <pin> <folder>: downloads the file a model pin names into <folder>, under the name
# the pin's URL gives it, and checks its sha256 against the pin's. A mismatch, or a pin with no
# sha256, exits 1 and leaves no file. An empty pin fetches nothing. The pin is
# <url>#sha256=<64 hex digits>, as rails49/.github docs/MODELS.md gives it.
set -eu

pin=$1
folder=$2
[ -n "$pin" ] || exit 0

url=${pin%%#sha256=*}
sha256=${pin#*#sha256=}
if [ "$url" = "$pin" ]; then
    echo "fetch-model.sh: $pin has no #sha256=" >&2
    exit 1
fi

file=$folder/${url##*/}
mkdir -p "$folder"
trap 'rm -f "$file.part"' EXIT
curl -fsSLo "$file.part" "$url"
if ! echo "$sha256  $file.part" | sha256sum -c --status -; then
    echo "fetch-model.sh: ${url##*/} does not match the sha256 of its pin" >&2
    exit 1
fi
mv "$file.part" "$file"
