#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
for app in todo agenda; do
  uv venv --allow-existing --python 3.12 "$app/.venv"
  uv pip install --python "$app/.venv/bin/python" -r "$app/requirements.txt"
done
bash scripts/test.sh
