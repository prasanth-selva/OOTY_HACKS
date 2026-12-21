# Offline Execution

FIRELINE is designed to run without continuous internet. After dependencies and artifacts exist,
no runtime component calls an external service, and no frontend asset is loaded from a CDN.

## What is local

- All datasets are local files under `datasets/raw/` and `datasets/processed/` (Parquet).
- Models are local `joblib` artifacts with JSON metadata and SHA-256 verification.
- Evaluation, benchmark, verification, and submission artifacts are local JSON/CSV/Markdown/ZIP.
- The backend binds to `127.0.0.1` and reads only local files.
- The frontend uses system fonts and local code; Vite dev proxy points to `127.0.0.1:8000`.
- Adaption AI is blocked and never contacted; no network call is attempted.

## Setup (requires network once)

```bash
scripts/setup.sh
```

This runs `uv sync --extra dev --group dev`, optionally installs the Playwright Chromium browser,
prepares processed datasets from the official archive when missing, and runs
`pnpm install --frozen-lockfile` in `frontend/`.

## Runtime without network

```bash
# Core CLI
.venv/bin/fireline verify
.venv/bin/fireline simulate --scenario CAL01 --cutoff 42 --strategy optimized --steps 6 --seed 2026
.venv/bin/fireline infer --output /tmp/blind_offline.csv
.venv/bin/fireline adaption-status

# Local services (loopback only)
scripts/run_backend.sh
scripts/run_frontend.sh
```

All CLI subcommands use only local files. `fireline prepare` needs the archive present locally.
`fireline train`, `infer`, `simulate`, `benchmark`, `verify`, `package`, and `adaption-status`
perform no network I/O.

## Offline proof script

`scripts/offline_check.sh` runs the core workflow inside a network namespace with no external
connectivity (`unshare -rn`):

1. Attempts a TCP connection to `1.1.1.1:80` and fails (proves isolation).
2. Runs `fireline verify` (8 required checks pass).
3. Runs a 6-step optimized CAL01 simulation → `final_affected = 1541`, seed 2026.
4. Runs `fireline infer` to a temporary path and compares its SHA-256 with the repository blind
   export (`050b7290c1447b651e8adfbae1b15a9b25cbe1e2c8fabe0610621b1ffa89ddbc`); they match.
5. Runs `fireline adaption-status` (returns blocked, no external call).

Observed result in this workspace: exit code 0, all checks passed; the network-unavailable check
printed "Network namespace: external connection blocked."

Requirements: Linux with user namespaces enabled (`unshare -rn true` succeeds). If `unshare` is
not permitted on a host, the script cannot provide the namespace proof; run the CLI commands
normally instead.

## Dependency audit offline note

`pip-audit` needs its advisory database. In this workspace it ran online and reported "No known
vulnerabilities found" after upgrading four packages
(`fastapi 0.168.4`, `starlette 1.11.2`, `pyarrow 27.0.0`, `pytest 9.2.0`).
For fully offline verification runs, set `FIRELINE_SKIP_AUDIT=1 scripts/verify.sh`; the result
must then be described as "dependency audit skipped (offline)".

## Browser tests offline

The Playwright browser binary is downloaded once (`playwright install chromium`). After that,
browser tests run against local servers only:

```bash
scripts/run_backend.sh &
scripts/run_frontend.sh &
.venv/bin/python -m pytest tests/e2e -q
```

If the browser is absent or the dev server is not reachable, the e2e tests skip with a reason.

## Reproducibility notes

- Python 3.12 (`requires-python = ">=3.12,<3.13"`), pinned dependencies in `pyproject.toml` and
  `uv.lock`.
- Node.js 20+ with `pnpm` and committed `frontend/pnpm-lock.yaml`.
- Deterministic seeds: training `2026`; benchmark seeds `2026–2030`; physics forecast seed `777`;
  simulation default seed `2026`; per-step risk seeds `9100 + step`.
- Randomised tests are avoided; model training and offline inference reproduce the same export
  SHA-256.
