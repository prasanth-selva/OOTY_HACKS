#!/usr/bin/env bash
# Run the full verification suite: lint, tests, security checks, build, and artifact checks.
# Set FIRELINE_SKIP_AUDIT=1 to skip pip-audit (for example, when completely offline).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PYTHON="${PYTHON:-.venv/bin/python}"
STATUS=0

step() {
  local name="$1"
  shift
  echo "==> $name"
  if ! "$@"; then
    echo "FAILED: $name" >&2
    STATUS=1
  fi
}

step "ruff check" .venv/bin/ruff check src backend tests scripts
step "ruff format check" .venv/bin/ruff format --check src backend tests
step "pytest" "$PYTHON" -m pytest -q
step "bandit" .venv/bin/bandit -q -r src backend -x tests -ll
if [ "${FIRELINE_SKIP_AUDIT:-0}" != "1" ]; then
  step "pip-audit" .venv/bin/pip-audit --progress-spinner off
fi
step "fireline verify" "$PYTHON" -m fireline.cli verify
step "frontend typecheck" bash -c 'cd frontend && pnpm typecheck'
step "frontend lint" bash -c 'cd frontend && pnpm lint'
step "frontend build" bash -c 'cd frontend && pnpm build'

if [ "$STATUS" -ne 0 ]; then
  echo "Verification completed with failures." >&2
  exit 1
fi
echo "All verification steps passed."
