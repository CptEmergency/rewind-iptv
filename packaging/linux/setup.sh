#!/usr/bin/env bash
set -euo pipefail
payload_line=$(awk '/^__REWIND_PAYLOAD__$/ { print NR + 1; exit }' "$0")
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
tail -n "+$payload_line" -- "$0" | tar -xzf - -C "$stage"
if [[ $# -eq 0 ]]; then
    set -- --gui
fi
bash "$stage/install.sh" "$@"
exit 0
__REWIND_PAYLOAD__
