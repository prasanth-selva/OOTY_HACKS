# Development Progress

## Completed

### Phase 1 — Data foundation
- Read both official problem statements and profiled all ten supplied tables.
- Implemented safe ZIP ingestion (member allow-list, path-traversal/symlink rejection, size
  limits, unchanged raw copies) and deterministic preprocessing with unit normalisation,
  sentinel-to-null conversion, exact deduplication, and SHA-256 fingerprinting.
- Added availability-safe checkpoint views (`available_step <= T` and `event_step <= T`).
- Generated JSON/Markdown data-quality, inventory, lineage, coverage, and feature-dictionary
  reports under `datasets/metadata/generated/`.
- Validated 10 tables, 103,005 raw rows, 101,235 processed rows.

### Phase 2 — BLACKOUT reconstruction and predictive baseline
- Implemented reliability-weighted temporal/spatial reconstruction with coverage, conflict,
  uncertainty, and sensor-reliability layers.
- Trained CAL01-only logistic models with forward-checkpoint validation; selected predictors by
  Brier score; added SHA-256-verified local artifact loading.
- Added probability projection for logical invariants and a strict provisional blind export
  validator (40,960 rows + SHA-256 sidecar).

### Phase 3 — Physics, agents, optimisation, fusion
- Implemented the vectorised seeded cellular spread kernel calibrated from
  `historical_transitions.csv` (12,000 rows, training Brier 0.1163; burn duration 6, spread bias
  0.0, suppression strength 0.9, decay 0.12, extinguish threshold 0.55).
- Implemented Monte Carlo forecast probabilities (24 members, horizon 6) and physics–ML fusion
  with leakage-safe calibrator/weight selection (validation 54, holdout 66) and fusion weights
  1.0 for both new-spread horizons.
- Implemented data-driven unit roster, unit state machine, A* pathfinding, suppression sectors,
  capacity/cooldown semantics, and violation auditing.
- Implemented `none`, `conventional`, and `optimized` planners with Dijkstra cost maps, uncertainty
  weighting, candidate non-overlap, Hungarian solver with greedy fallback, and receding-horizon
  forecast risk.
- Built strategy benchmark with common random numbers (5 seeds, nominal + wind-shift), zero
  constraint violations, and artifact exports.
- Added verification checks (`fireline verify`) and submission packaging (`fireline package`).

### Phase 4 — Backend, frontend, tests, docs, scripts
- Built FastAPI backend: typed errors, bounded threadpool simulation jobs with progress, SSE,
  cancellation, deterministic result cache, bounded TTL caches, gzip, safe file responses.
- Built React/TypeScript frontend with 10 pages: Mission Control, Terrain Intelligence, Predictive
  Intelligence, BLACKOUT Command, Containment Ops, Simulation Lab, Strategy Comparison, Adaption
  AI Lab, Evaluation Center, Technical Reports; shared Canvas 2D 64×64 map, optional lazy Three.js
  terrain view, ECharts, GSAP transitions with reduced-motion support.
- Added tests: 70 unit/integration/API tests plus 14 Playwright browser tests.
- Upgraded dependencies to remove known advisories: fastapi 0.168.4, starlette 1.11.2,
  pyarrow 27.0.0, pytest 9.2.0; `pip-audit` reports no known vulnerabilities.
- Added scripts: `setup.sh`, `train_all.sh`, `run_backend.sh`, `run_frontend.sh`, `verify.sh`,
  `offline_check.sh`, `adaption_preflight.py`.
- Wrote architecture, physics, agents, optimisation, evaluation, offline, submission, limitations,
  and judge-demo documentation.

## In progress / pending owner action

- Adaption AI: blocked. No API key, SDK, or authenticated experiment exists. Tooling and
  documentation are ready; owner authentication and a verified run are required.
- Official portal submission schema: not released. Provisional schema, adapter, and package ready.
- Portal upload and git push/deploy: not performed (owner actions).

## Test and check evidence (final workspace state)

- `pytest tests` (unit, data, intelligence, API): 70 passed; the 14 e2e cases skip when no
  Playwright browser path is configured.
- `pytest tests/e2e` with local servers and Playwright Chromium: 14 passed.
- `ruff check src backend tests scripts`: all checks passed.
- `ruff format --check src backend tests scripts`: all formatted.
- `bandit -q -r src backend -x tests`: exit 0, no findings.
- `pip-audit`: no known vulnerabilities found.
- Frontend: `pnpm typecheck` clean, `pnpm lint` clean, `pnpm build` succeeded.
- `fireline verify`: status `ok`; all 8 required checks pass; `adaption_ai` non-blocking blocked.
- `fireline package`: bundle built, manifest verification `ok`.
- `scripts/offline_check.sh`: passed in network namespace; offline verify, simulate, and inference
  reproduced the repository blind export SHA-256.
- Earlier phase history: Phase 1 reruns passed 7 then 14 tests; training ~2.4 s and inference
  completed before the physics/fusion additions.

## Blockers

- Adaption AI integration needs owner authentication and real experiment evidence.
- Official submission schema not released.
