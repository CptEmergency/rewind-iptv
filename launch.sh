#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if ! command -v python3 >/dev/null; then
    echo 'Python 3 is required. Install python3 and python3-venv with your package manager.' >&2
    exit 1
fi
exec python3 -m rewind.launcher "$@"
