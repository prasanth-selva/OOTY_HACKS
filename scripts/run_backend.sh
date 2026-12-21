#!/usr/bin/env bash
# Start the local FastAPI backend (loopback only).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

export FIRELINE_PROJECT_ROOT="${FIRELINE_PROJECT_ROOT:-$ROOT}"
exec .venv/bin/uvicorn backend.main:app \
  --host "${FIRELINE_HOST:-127.0.0.1}" \
  --port "${FIRELINE_PORT:-8000}"
