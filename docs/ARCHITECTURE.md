# Architecture

## Overview

FIRELINE is a local-first, CPU-only system with four layers that share one data contract:
the 64 × 64 grid (100 m cells, 10-minute steps) and a strict arrival-time gate
(`available_step <= T`). No layer calls an external service at runtime.

```
Official archive (ZIP)
        │  fireline prepare (safe extraction, schema validation, normalisation)
        ▼
datasets/raw + datasets/processed (Parquet) + datasets/metadata/generated (JSON/MD)
        │
        ├──► fireline train ──► models/blackout_logistic.joblib (+ metadata, physics_fusion.json)
        │                       evaluation/model_evaluation.json
        ├──► fireline infer ──► outputs/blind_predictions_provisional.csv (+ .sha256)
        ├──► fireline benchmark ──► outputs/benchmarks/* + evaluation/strategy_benchmark_*.json
        ├──► fireline verify ──► evaluation/verification.json
        └──► fireline package ──► outputs/submission/MANIFEST.json + FIRELINE_submission_bundle.zip

Backend (FastAPI) reads datasets/processed, models/, evaluation/, outputs/, docs/ and exposes /api/*
        │
        ▼
Frontend (React + TypeScript) consumes /api/* through the Vite dev proxy (or same-origin build)
```

## Repository map

| Path | Role |
|---|---|
| `src/fireline/data/` | Safe ZIP ingestion, schema contracts, normalisation, deduplication, quality reports |
| `src/fireline/intelligence/world.py` | Grid constants, terrain fields, slope, vegetation factors, weather series, wind shift |
| `src/fireline/intelligence/blackout.py` | Availability-safe state reconstruction with reliability and uncertainty |
| `src/fireline/intelligence/prediction.py` | Feature builder, logistic models, validation, physics fusion wiring, trusted loading, blind export |
| `src/fireline/intelligence/forecast.py` | Physics Monte Carlo forecast, recalibration, leakage-safe weight selection, fusion artifact |
| `src/fireline/intelligence/sensor_health.py` | Source reliability, delays, conflicts, staleness, blackout counts |
| `src/fireline/intelligence/simulation.py` | Seeded cellular spread kernel, deterministic `run_simulation`, trace snapshots |
| `src/fireline/intelligence/agents.py` | Data-driven unit roster, unit state machine, A* movement, suppression, cooldown, violation checks |
| `src/fireline/intelligence/optimization.py` | Travel cost maps, candidate sectors, planners (`none`, `conventional`, `optimized`), assignment solver |
| `src/fireline/intelligence/benchmark.py` | Receding-horizon strategy runner, multi-seed aggregation, comparisons |
| `src/fireline/evaluation.py` | Verification checks and submission bundle builder |
| `src/fireline/export_schema.py` | Provisional schema loader/adapter |
| `src/fireline/cli.py` | Offline CLI entry point |
| `backend/` | FastAPI app: config, bounded job manager, repository/service layer, routes, schemas |
| `frontend/` | Vite/React/TypeScript UI |
| `configs/submission_schema.json` | Provisional submission schema (official schema not released) |
| `scripts/` | Setup, retrain, run, verify, offline proof, Adaption preflight |
| `tests/` | Unit, integration, API contract, and Playwright browser tests |

## Scientific pipeline

1. **Prepare.** Validate archive membership, reject traversal/symlink paths, copy members to
   `datasets/raw/` unchanged, normalise mixed units, map sentinels to null, drop exact duplicates
   deterministically, write Parquet and fingerprint every table.
2. **Reconstruct.** For scenario `S` and checkpoint `T`, filter thermal/weather packets by
   `available_step <= T` and `event_step <= T`, compute per-source reliability from quality hint,
   age, cross-source agreement, and diversity, then fuse spatially and temporally to produce
   per-cell active/affected probabilities, coverage, conflict, uncertainty, and weather summaries.
3. **Train and predict.** Build cell features from the reconstructed checkpoint only, train
   CAL01-only logistic models, select predictors on a forward checkpoint split, validate physics
   fusion, then persist a fingerprinted bundle. Inference verifies the bundle SHA-256 before use.
4. **Simulate.** Advance a seeded cellular automaton with logistic neighbour ignition calibrated
   from `historical_transitions.csv`; optional Monte Carlo forecast members support risk-based
   planning and the physics-fusion probability layer.
5. **Coordinate and optimise.** Units load from the supplied resources table. Planners produce
   sector assignments; a bounded Hungarian solver with greedy fallback pairs units to candidates;
   units move via A* under per-step budgets, treat up to 3 cells per step, and cool down when
   capacity is exhausted.
6. **Benchmark and verify.** Strategies share initial state, weather, calibration, and random
   seeds. Verification checks data fingerprints, model provenance, fusion validity, export
   invariants, zero constraint violations, future-leakage immunity, and offline readiness.

## Backend design

- **Process model:** single local Uvicorn process. Simulation runs execute in a bounded
  `ThreadPoolExecutor` (default 2 workers, max 24 jobs); completed results are cached by a
  canonical hash of the request (capped LRU).
- **Progress and cancellation:** jobs expose status, progress fraction, trace endpoints, and an SSE
  stream (`event: progress` / `event: done`). Cancellation raises inside the simulation progress
  callback.
- **Caching:** repository readers cache parsed artifacts with a short TTL and bounded size;
  evidence caches are cleared when a new submission package is built.
- **Error contract:** errors return `{"error": {"code": "...", "message": "..."}}` with 404
  (missing scenario/checkpoint/artifact), 409 (artifact not ready), or 422 (invalid request).
- **Validation:** Pydantic request models forbid unknown fields and enforce ranges; truth-mode
  simulation is rejected for blind scenarios; wind-shift offset must be within the horizon;
  blackout sources must be one of the supplied sensor IDs.
- **Security posture:** loopback binding by default, CORS limited to local frontend origins, file
  responses restricted to resolved paths inside the project root, and no arbitrary file paths from
  user input. No authentication is implemented because the app is local-only and read-mostly;
  see `docs/LIMITATIONS.md`.

### API surface (`/api`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Service and artifact readiness |
| GET | `/terrain` | Columnar terrain layers (4,096 cells) |
| GET | `/datasets/{report_name}` | Generated dataset quality reports |
| GET | `/scenarios`, `/scenarios/{id}/checkpoints` | Scenario and checkpoint catalogue |
| GET | `/scenarios/{id}/sensor-health/{step}` | Source reliability, conflicts, delays |
| GET | `/blackout/{id}/{step}` | Availability-safe reconstruction |
| GET | `/forecast/{id}/{step}` | Four probability targets + model metadata |
| GET | `/overview/{id}/{step}` | Combined mission state, alerts, resources |
| GET | `/models/metadata` | Trusted model metadata |
| GET | `/evaluation`, `/evaluation/center`, `/evaluation/verification` | Evidence and checks |
| POST/GET | `/simulations`, `/simulations/{job}`, `/trace`, `/cancel`, `/events` | Simulation jobs |
| GET | `/strategies/comparison?tag=...`, `/strategies/replay` | Benchmarks and synchronised replays |
| GET | `/adaption/status` | Truthful Adaption AI state |
| GET | `/reports`, `/reports/{filename}` | Technical Markdown documents |
| GET | `/exports/schema`, `/exports/blind.csv`, `/exports/benchmark/{tag}.{json,csv}` | Downloads |
| POST/GET | `/exports/package` | Build/download submission bundle |
| GET | `/submission` | Manifest, package readiness, schema info |

## Frontend design

- React 18 + TypeScript strict + Vite 6 + Tailwind CSS; state in small Zustand store (scenario,
  checkpoint, graphics quality); data fetch hook `useApi` with abort, retry, and offline hints.
- **10 pages:** Mission Control (`/`), Terrain Intelligence (`/terrain`), Predictive Intelligence
  (`/predictive`), BLACKOUT Command (`/blackout`), Containment Ops (`/containment`), Simulation
  Lab (`/simulation`), Strategy Comparison (`/strategies`), Adaption AI Lab (`/adaption`),
  Evaluation Center (`/evaluation`), Technical Reports (`/reports`).
- **Maps:** shared `GridCanvas` renders 64 × 64 data to an offscreen `ImageData` then scales to
  canvas; layers include terrain, fire probability, reconstruction, sensor coverage, risk,
  simulation trace, and sector overlays. Optional `Terrain3D` uses Three.js and is lazy-loaded
  when graphics quality allows it.
- **Charts:** ECharts is code-split; output chunk is intentionally lazy except the chart bundle.
- **Motion/accessibility:** GSAP page transitions respect `prefers-reduced-motion`; keyboard cell
  inspection on the map; visible focus styles; semantic headings and labels.
- **No external assets:** local fonts/system stack; works without internet.

## Jobs and caching diagram

```
POST /api/simulations ──► validation ──► cache hit? ──► return cached result (from_cache=true)
                                           │ miss
                                           ▼
                                  enqueue ThreadPoolExecutor job
                                           │
                    run_strategy(progress_callback) ──► job.progress updates
                                           │
                         ┌─────────────────┴──────────────────┐
                         ▼                                    ▼
                GET /simulations/{id} (poll)         GET /simulations/{id}/events (SSE)
```

## Known architecture limits

- Jobs are in-memory; restarting the backend clears job history (results are cached only in memory).
- SQLite is not used: all persistent state is files with recorded fingerprints.
- The backend reads generated artifacts; it does not train or preprocess on demand. Run
  `scripts/train_all.sh` after changing data or scientific code.
- The dev frontend uses the Vite proxy; for a static deployment, serve the built `frontend/dist`
  behind a reverse proxy that maps `/api` to the backend (not required for the local demo).
