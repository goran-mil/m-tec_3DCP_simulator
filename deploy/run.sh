#!/usr/bin/env bash
# Start the simulator on Linux (Raspberry Pi OS / Debian / Ubuntu).
# Creates the venv in .venv on first run and installs requirements.txt when it
# changed. Extra arguments are passed on, e.g.:  deploy/run.sh --config my.yaml
set -euo pipefail

cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-python3}"

if [ ! -x .venv/bin/python ]; then
    echo "Creating virtual environment in .venv ..."
    "$PYTHON" -m venv .venv
fi

# Install dependencies when requirements.txt is newer than the last install
if [ ! -f .venv/.installed ] || [ requirements.txt -nt .venv/.installed ]; then
    echo "Installing requirements ..."
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/python -m pip install -r requirements.txt
    touch .venv/.installed
fi

exec .venv/bin/python -m simulator "$@"
