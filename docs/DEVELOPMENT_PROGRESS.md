# Development Progress

## Phase 3 Adaption AI — authenticated and evaluated 23 December 2026

- Recovered legitimate SDK authentication with a replacement credential stored only in ignored
  `.env`; read-only dataset listing and free cost estimation succeed.
- Executed two bounded Invent pilots for 4 total credits with genuine provider IDs and SHA-256
  artifact evidence; no official competition or blind dataset was uploaded.
- Accepted 25/30 rows from the final pilot after schema, physical, logical, duplication, and
  leakage checks; retained all rejection reasons.
- Compared all four targets under the Phase 2 rolling-origin protocol. The assisted candidate did
  not pass every non-regression gate, so Phase 2 Extra Trees remains deployed.
- Upgraded the Adaption Lab to separate authentication, capability, credit, generation, local
  validation, and model-selection states. Core execution remains offline.

## Phase 2 scientific optimization — completed 22 December 2026

- Froze the original full-platform baseline at local commit `cd2bc75` and annotated tag
  `phase2-pre-optimization`; no push or deployment was performed.
- Diagnosed the weak-target failure as a moving-front representation gap plus stale sparse thermal
  evidence, not a positive-class indexing or coordinate inversion defect.
- Added 28 leakage-safe propagation, neighborhood, wind, terrain, fuel, moisture, distance, and
  coverage features.
- Compared logistic regression, Random Forest, Extra Trees, HistGradientBoosting, and XGBoost over
  rolling origins 30/42/54 with monotone cross-fitted calibration.
- Selected Extra Trees for all four targets; development-only thresholds make precision, recall,
  and F1 explicit without changing official probability outputs.
- Improved checkpoint-66 regression ROC-AUC from 0.431→0.741 (active), 0.385→0.645 (new 30m),
  0.350→0.800 (new 60m), and 0.901→0.969 (cumulative). Checkpoint 66 is documented as previously
  inspected, not independent.
- Reworked physics-fusion selection to retain at least 98% of ML PR-AUC and ROC-AUC; evidence
  selects weight 0.0 for both horizons rather than silently discarding ML with weight 1.0.
- Tested three containment variants. All improved coordination but regressed affected-area
  reduction, so the original planner was restored. All variants retained zero constraint
  violations.
- Regenerated the provisional 40,960-row blind export with SHA-256
  `84a5440d25152aabea9ee5d54cd0399e63a65e96b707e2b19c5f36d5d1df5425`.
- Added machine-readable diagnostics, experiment ledger, calibration/PR curves, and before/after
  UI evidence.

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
