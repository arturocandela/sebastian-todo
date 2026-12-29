#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
bash -n hermes/rutines.sh
for app in todo agenda; do
  "$app/.venv/bin/python" -W error "$app/proves.py"
done
