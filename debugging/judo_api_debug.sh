#!/usr/bin/env bash
set -euo pipefail
exec python3 "$(dirname -- "$0")/judo_api_debug.py" "$@"
