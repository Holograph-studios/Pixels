#!/usr/bin/env bash
# Portable macOS & Linux launcher for Pixels
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."

if [[ -x ".venv/bin/python" ]]; then
    exec .venv/bin/python main.py "$@"
elif command -v python3 >/dev/null 2>&1; then
    exec python3 main.py "$@"
elif command -v python >/dev/null 2>&1; then
    exec python main.py "$@"
else
    echo "Could not find Python 3. Install Python 3.10+ or create a .venv first." >&2
    exit 1
fi
