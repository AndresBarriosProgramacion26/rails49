#!/bin/sh
# fetch-model.sh <pin> <folder>: downloads the file a model pin names into <folder>, under the name
# the pin's URL gives it, and checks its sha256 against the pin's. A mismatch, or a pin with no
# sha256, exits 1 and leaves no file. An empty pin fetches nothing. The pin is
# <url>#sha256=<64 hex digits>, as the root docs/MODELS.md gives it.
#
# A download that fails is tried 4 times in all, FETCH_MODEL_RETRY_DELAY seconds apart (5 when
# unset). A 4xx answer other than 408 and 429 is not tried again. A try ends when it has no
# connection after 10 s, gets less than 1000 bytes/s for 30 s, or has taken 120 s (--max-time).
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
tries=4
while :; do
    code=0
    status=$(curl -fsSL --connect-timeout 10 --speed-limit 1000 --speed-time 30 \
        --max-time 120 -w '%{http_code}' -o "$file.part" "$url") || code=$?
    [ "$code" -ne 0 ] || break
    case $status in
    408 | 429) ;;
    4??) exit "$code" ;;
    esac
    tries=$((tries - 1))
    [ "$tries" -gt 0 ] || exit "$code"
    sleep "${FETCH_MODEL_RETRY_DELAY:-5}"
done
if ! echo "$sha256  $file.part" | sha256sum -c --status -; then
    echo "fetch-model.sh: ${url##*/} does not match the sha256 of its pin" >&2
    exit 1
fi
mv "$file.part" "$file"
