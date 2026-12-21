#!/usr/bin/env bash
# Install Python and frontend dependencies, and prepare processed datasets if needed.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required: https://docs.astral.sh/uv/" >&2
  exit 1
fi
if ! command -v pnpm >/dev/null 2>&1; then
  echo "pnpm is required: https://pnpm.io/installation" >&2
  exit 1
fi

uv sync --extra dev --group dev

if [ "${FIRELINE_SKIP_PLAYWRIGHT:-0}" != "1" ]; then
  if .venv/bin/python -c "import playwright" >/dev/null 2>&1; then
    .venv/bin/playwright install chromium || {
      echo "Chromium download failed; browser tests will skip until it succeeds." >&2
    }
  fi
fi

ARCHIVE="PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip"
if [ -f "$ARCHIVE" ] && [ ! -f datasets/processed/historical_transitions.parquet ] \
  && [ ! -f datasets/processed/core_reference__historical_transitions.parquet ]; then
  .venv/bin/python -m fireline.cli prepare --archive "$ARCHIVE"
fi

(cd frontend && pnpm install --frozen-lockfile)

echo "Setup complete. Next: scripts/train_all.sh"
