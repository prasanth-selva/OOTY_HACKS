#!/usr/bin/env bash
# Start the Vite dev server for the FIRELINE UI (proxies /api to 127.0.0.1:8000).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/frontend"

exec pnpm dev --host 127.0.0.1 --port 5173
