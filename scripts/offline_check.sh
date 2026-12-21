#!/usr/bin/env bash
# Prove that the core CLI pipeline runs with no network namespace (no external connectivity).
# Requires user namespaces (unshare -rn), which are available on most Linux hosts.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PYTHON="${PYTHON:-.venv/bin/python}"
OUT="${TMPDIR:-/tmp}/fireline_offline_sim.json"
OUT_BLIND="${TMPDIR:-/tmp}/fireline_offline_blind.csv"

unshare -rn bash -euo pipefail -c "
  # Confirm external networking is unavailable in this namespace.
  if $PYTHON -c 'import socket; socket.create_connection((\"1.1.1.1\", 80), timeout=2)' >/dev/null 2>&1; then
    echo 'Network is still reachable; offline proof failed.' >&2
    exit 1
  fi
  echo 'Network namespace: external connection blocked.'
  $PYTHON -m fireline.cli verify
  $PYTHON -m fireline.cli simulate \
    --scenario CAL01 --cutoff 42 --strategy optimized --steps 6 --seed 2026 \
    --output '$OUT'
  $PYTHON -m fireline.cli infer --output '$OUT_BLIND'
  $PYTHON -m fireline.cli adaption-status
"

$PYTHON -c "
import hashlib, json
from pathlib import Path
payload = json.loads(Path('$OUT').read_text())
print('Offline simulation OK:', payload['strategy'], 'final_affected=', payload['final_affected'])
offline_sha = hashlib.sha256(Path('$OUT_BLIND').read_bytes()).hexdigest()
repo_sha = hashlib.sha256(Path('outputs/blind_predictions_provisional.csv').read_bytes()).hexdigest()
assert offline_sha == repo_sha, 'offline inference output differs from repository export'
print('Offline inference matches repository blind export SHA-256:', offline_sha)
"
