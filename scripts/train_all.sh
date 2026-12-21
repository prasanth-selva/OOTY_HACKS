#!/usr/bin/env bash
# Rebuild every derived artifact deterministically from the official archive.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-.venv/bin/python}"
ARCHIVE="${FIRELINE_ARCHIVE:-PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip}"

if [ ! -f datasets/processed/core_reference__terrain.parquet ]; then
  if [ ! -f "$ARCHIVE" ]; then
    echo "Official archive not found: $ARCHIVE" >&2
    exit 1
  fi
  "$PYTHON" -m fireline.cli prepare --archive "$ARCHIVE"
fi
"$PYTHON" -m fireline.cli train
"$PYTHON" -m fireline.cli infer
"$PYTHON" -m fireline.cli benchmark --all --seeds 5
"$PYTHON" -m fireline.cli verify
"$PYTHON" -m fireline.cli package
