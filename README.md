# FIRELINE

**Adaptive Wildfire Intelligence and Autonomous Containment Platform** for OOTY HACKS 2026 —
Mission 01 (**THE FIRELINE**) and the 12th-Hour Bonus Mission (**THE BLACKOUT**).

FIRELINE is an offline-first platform that reconstructs hidden wildfire state from unreliable
multi-source observations, predicts cell-level fire probabilities, simulates terrain- and
weather-driven spread, coordinates six constrained firefighting units, and benchmarks intervention
strategies under identical random seeds. It includes a FastAPI backend, a 10-page React/TypeScript
operations UI, a CLI, reproducible evidence artifacts, and automated tests.

> **Scope and honesty.** The supplied data is a synthetic benchmark. All metrics below are measured
> on that benchmark. FIRELINE makes no claim of real-world wildfire accuracy, and the predictive
> weaknesses are documented in [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Current status

| Area | State |
|---|---|
| Data ingestion, validation, preprocessing | Complete; 10 tables, 103,005 raw rows, 101,235 processed rows |
| BLACKOUT reconstruction and sensor health | Complete; availability-safe and future-leakage tested |
| Predictive models + physics fusion | Complete; weak ranking on 3 of 4 targets is documented |
| Provisional blind export | Complete; 40,960 rows, SHA-256 sidecar |
| Physics simulation, agents, optimisation, benchmark | Complete; zero constraint violations |
| FastAPI backend and React UI | Complete; typed API tests and 14 Playwright browser checks pass |
| Adaption AI | **Blocked** — no `ADAPTION_API_KEY`, official SDK, or completed experiment; see below |
| Official portal submission schema | **Not released** — provisional schema plus configurable adapter only |

## Quick start

```bash
# 1. Install Python 3.12 + frontend dependencies (needs uv and pnpm)
scripts/setup.sh

# 2. Rebuild every derived artifact from the official archive
scripts/train_all.sh

# 3. Start backend (terminal A) and UI (terminal B)
scripts/run_backend.sh     # http://127.0.0.1:8000
scripts/run_frontend.sh    # http://127.0.0.1:5173

# 4. Verify everything
scripts/verify.sh
scripts/offline_check.sh   # runs core CLI with no network namespace
```

Manual CLI equivalent:

```bash
uv run fireline prepare --archive PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip
uv run fireline train
uv run fireline infer
uv run fireline benchmark --all --seeds 5
uv run fireline verify
uv run fireline package
uv run pytest -q
```

Requirements: Linux, Python 3.12, `uv`, Node.js 20+ with `pnpm`. CPU-only; no CUDA required.

## Measured results

### Strategy benchmark (CAL01 checkpoint 42, 30 steps = 5 h, seeds 2026–2030, common random numbers)

| Strategy | Nominal final affected (mean ± std) | Reduction vs none | Wind-shift final affected | Reduction | Violations |
|---|---:|---:|---:|---:|---:|
| No intervention | 2971.4 ± 52.1 | — | 3377.8 ± 40.9 | — | 0 |
| Conventional baseline | 2968.2 ± 53.8 | 0.11% | 3377.2 ± 41.5 | 0.02% | 0 |
| AI-optimised adaptive | 2868.4 ± 57.7 | **3.47%** | 3268.4 ± 55.9 | **3.24%** | 0 |

Paired per-seed differences favour the optimised strategy on all 5 seeds (nominal: −70 to −126
cells; wind-shift: −88 to −179 cells). Unit travel was 28.2 km (optimised) versus 53.9 km
(conventional) in nominal runs. Containment was **not** reached within 30 steps by any strategy.
Full tables: [docs/EVALUATION_RESULTS.md](docs/EVALUATION_RESULTS.md).

### Predictive validation (CAL01 forward holdout, checkpoint 66)

| Target | Deployed predictor | Brier | PR-AUC | ROC-AUC | F1 @ 0.5 |
|---|---|---:|---:|---:|---:|
| `burning_now` | Logistic | 0.0962 | 0.0823 | 0.4314 | 0.000 |
| `affected_now` | Logistic | 0.1203 | 0.9505 | 0.9009 | 0.878 |
| `new_affected_3` (30 min) | Physics fusion (weight 1.0) | 0.0566 | 0.0455 | 0.3853 | 0.000 |
| `new_affected_6` (60 min) | Physics fusion (weight 1.0) | 0.0927 | 0.0723 | 0.3503 | 0.000 |

Physics fusion improves Brier score over the reconstruction baseline by 14.1% (30 min) and 12.7%
(60 min), but discrimination is poor and thresholded F1 is zero. Only cumulative affected has
useful classification skill. Treat all other targets as research signals, not decisions.

## What runs where

- **CLI** (`src/fireline/cli.py`): prepare, train, infer, simulate, benchmark, verify, package,
  adaption-status. All artifacts are written locally as files.
- **Backend** (`backend/`): FastAPI on `127.0.0.1:8000`, typed errors (`{"error": {...}}`), bounded
  background simulation jobs with SSE progress/cancel/caching, gzip, no external services.
- **Frontend** (`frontend/`): React 18, TypeScript strict, Vite, Tailwind, Zustand, ECharts,
  Canvas 2D 64×64 map, optional Three.js terrain view. Pages: Mission Control, Terrain
  Intelligence, Predictive Intelligence, BLACKOUT Command, Containment Ops, Simulation Lab,
  Strategy Comparison, Adaption AI Lab, Evaluation Center, Technical Reports.

## Adaption AI (mandatory integration, honestly blocked)

No `ADAPTION_API_KEY` exists in this environment, the official `adaption` SDK is not installed, and
no authenticated Adaption operation has been run. FIRELINE therefore reports `blocked` everywhere
(API `/api/adaption/status`, Adaption AI Lab page, `fireline adaption-status`,
`scripts/adaption_preflight.py`) and claims no Adaption dataset, run, model, metric, or credits.
The core pipeline works fully without Adaption. See
[docs/ADAPTION_AI_INTEGRATION.md](docs/ADAPTION_AI_INTEGRATION.md) for verified capabilities, the
required evidence manifest, owner authentication steps, and the completion gate.

## Integrity rules enforced in code and tests

- Only `CAL01` labels train or select models. `BLIND01`/`BLIND02` are inference-only.
- Packets are admitted only when `available_step <= T` and `event_step <= T`; injecting future
  thermal/weather packets does not change reconstruction or forecasts.
- Model artifacts are loaded only after SHA-256 verification against trusted metadata.
- Unit count and constraints come from `core_reference/resources.csv`, never hardcoded.
- No secrets in source; `.env` is gitignored; `.env.example` lists variable names only.
- Offline check executes `verify`, `simulate`, and `adaption-status` inside `unshare -rn`.

## Documentation

| Document | Contents |
|---|---|
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, modules, API, data flow |
| [REQUIREMENTS_TRACEABILITY.md](docs/REQUIREMENTS_TRACEABILITY.md) | Requirement-to-evidence register |
| [DATASET_ANALYSIS.md](docs/DATASET_ANALYSIS.md), [PREPROCESSING.md](docs/PREPROCESSING.md) | Data anomalies and deterministic pipeline |
| [ML_METHODOLOGY.md](docs/ML_METHODOLOGY.md), [BLACKOUT_INTELLIGENCE.md](docs/BLACKOUT_INTELLIGENCE.md) | Predictive layer and arrival-time reconstruction |
| [PHYSICS_SIMULATION.md](docs/PHYSICS_SIMULATION.md) | Spread kernel, calibration, uncertainty forecast |
| [MULTI_AGENT_SYSTEM.md](docs/MULTI_AGENT_SYSTEM.md) | Unit state machine, pathfinding, constraints |
| [RESOURCE_OPTIMIZATION.md](docs/RESOURCE_OPTIMIZATION.md) | Planners, assignment solver, benchmark protocol |
| [ADAPTION_AI_INTEGRATION.md](docs/ADAPTION_AI_INTEGRATION.md) | Blocked status, workflow, evidence gate |
| [EVALUATION_RESULTS.md](docs/EVALUATION_RESULTS.md) | All measured metrics and test evidence |
| [OFFLINE_EXECUTION.md](docs/OFFLINE_EXECUTION.md) | Offline proof and reproducible setup |
| [SUBMISSION_GUIDE.md](docs/SUBMISSION_GUIDE.md) | Provisional schema, adapter, package |
| [LIMITATIONS.md](docs/LIMITATIONS.md) | Known weaknesses and non-claims |
| [JUDGE_DEMO_GUIDE.md](docs/JUDGE_DEMO_GUIDE.md) | 7-minute walkthrough and talking points |
| [DEVELOPMENT_PROGRESS.md](docs/DEVELOPMENT_PROGRESS.md) | Phase history and verification log |
