#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
source scripts/python.sh
exec "$PY" -m scripts.eval "$@"
