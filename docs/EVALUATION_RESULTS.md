# Evaluation Results

## Adaption AI synthetic-data experiment — 23 December 2026

The authenticated Invent run `0008ecbc-4c46-446e-8388-dbdb68b510fb` generated 30 isolated
synthetic wildfire/BLACKOUT cases for 3 credits. Strict local validation accepted 25 (83.3%) and
rejected 5. No official or blind data was uploaded. The candidate was compared under the same
rolling-origin development protocol:

| Target | Baseline Brier → assisted | Baseline PR-AUC → assisted | Baseline ROC-AUC → assisted | Gate |
|---|---:|---:|---:|---|
| `affected_now` | 0.053275 → 0.053148 | 0.944983 → 0.942187 | 0.973715 → 0.969193 | Pass |
| `burning_now` | 0.065213 → 0.064962 | 0.198065 → 0.199660 | 0.818502 → 0.810421 | Fail: ROC-AUC |
| `new_affected_3` | 0.043014 → 0.043040 | 0.097401 → 0.101444 | 0.766996 → 0.756157 | Pass |
| `new_affected_6` | 0.073921 → 0.074316 | 0.200530 → 0.190567 | 0.796085 → 0.785232 | Fail: PR-AUC |

The rule requires every target's primary development metric to be non-degrading and Brier to
remain within 1%. The candidate failed, so Phase 2 remains deployed. Evidence and hashes are in
`experiments/adaption/0008ecbc-4c46-446e-8388-dbdb68b510fb/`.

## Phase 2 scientific optimization update

The exact pre-optimization state is frozen at commit `cd2bc75` / tag
`phase2-pre-optimization`. Model selection now uses rolling development origins 30, 42, and 54;
checkpoint 66 is previously inspected regression evidence.

| Target | Brier before → after | PR-AUC before → after | ROC-AUC before → after | F1 before → after |
|---|---:|---:|---:|---:|
| burning_now | 0.0962 → 0.0830 | 0.0823 → 0.1905 | 0.4314 → 0.7414 | 0.000 → 0.291 |
| affected_now | 0.1203 → 0.0610 | 0.9505 → 0.9853 | 0.9009 → 0.9692 | 0.878 → 0.943 |
| new_affected_3 | 0.0566 → 0.0554 | 0.0455 → 0.0858 | 0.3853 → 0.6450 | 0.000 → 0.144 |
| new_affected_6 | 0.0927 → 0.0824 | 0.0723 → 0.2345 | 0.3503 → 0.7999 | 0.000 → 0.338 |

All targets select monotone-calibrated Extra Trees. Development-selected thresholds are 0.190,
0.508, 0.069, and 0.182 respectively. Physics fusion weights are 0.0 because nonzero weights
failed the development PR-AUC/ROC-AUC retention gate. The regenerated blind export has 40,960
validated rows and SHA-256 `84a5440d25152aabea9ee5d54cd0399e63a65e96b707e2b19c5f36d5d1df5425`.

Containment experiments did not produce an admissible improvement. Three variants increased
coordination efficiency but reduced affected-area performance, so the 3.47% nominal / 3.24%
wind-shift baseline remains deployed with zero constraint violations. See
`docs/ROOT_CAUSE_ANALYSIS.md` and `experiments/scientific_optimization/ledger.json`.

The historical sections below preserve the frozen stage-1 evidence for comparison; they are not
the currently deployed predictive metrics.

All numbers below are measured from artifacts produced in this workspace on 21 December 2026
(synthetic benchmark only). Commands to reproduce are in each section.

## 1. Data and preprocessing

`fireline prepare --archive PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip`

- 10 CSV tables validated against exact schema contracts.
- 103,005 raw rows → 101,235 processed rows after deterministic exact-duplicate removal.
- 4,096 unique terrain cells; rock (unburnable) = 206.
- Missing terrain values: fuel_density 70, fuel_moisture 130; missing historical-transition
  moisture 303.
- Sensor sources: DRONE_A, DRONE_B, SAT_A, GROUND_A. Six units loaded from the resources table.
- Anomalies found and handled: mixed units (feet/metres, km/h vs m/s, percent vs fraction),
  `-999` sentinels, out-of-range values, 90 terrain duplicates, 120 transition duplicates,
  1,354 thermal duplicates, 171 weather duplicates.
- Every table has a 64-character SHA-256 fingerprint recorded in
  `datasets/metadata/generated/` and re-verified by `fireline verify`.

## 2. BLACKOUT reconstruction

- Every checkpoint reconstruction returns exactly 4,096 cells with bounded probabilities and
  active ≤ affected; rock cells have zero affected probability.
- At CAL01 step 42, 2,802 of 4,096 cells are observed (68.4%); 1,294 blackout cells; 7,333
  available packets are delayed (median 2 steps) and 313 observed cells show source conflict.
- Injecting future thermal/weather packets with `available_step = T + 1` does not change the
  checkpoint reconstruction (unit-tested for reconstruction and forecast).

## 3. Stage-1 predictive validation (frozen baseline)

Protocol: train cutoffs 18, 30, 42, 54 (16,384 rows); holdout cutoff 66 (4,096 rows). Selection by
Brier score. No `BLIND01`/`BLIND02` labels exist or are used.

### Baseline logistic vs reconstruction baseline

| Target | Selected predictor | Brier | Log loss | PR-AUC | ROC-AUC | Precision | Recall | F1 | ECE |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| burning_now | logistic | 0.09617 | 0.35239 | 0.08229 | 0.43143 | 0.00000 | 0.00000 | 0.00000 | 0.0821 |
| affected_now | logistic | 0.12030 | 0.38469 | 0.95054 | 0.90092 | 0.91033 | 0.84829 | 0.87821 | 0.0988 |
| new_affected_3 | reconstruction | 0.06589 | 0.57086 | 0.04431 | 0.39021 | 0.00000 | 0.00000 | 0.00000 | 0.0667 |
| new_affected_6 | reconstruction | 0.10621 | 0.70828 | 0.07370 | 0.38351 | 0.00000 | 0.00000 | 0.00000 | 0.1100 |

### Deployed physics fusion for new-spread targets (holdout 66)

| Target | Baseline Brier | Fused Brier | Brier improvement | Fused PR-AUC | Fused ROC-AUC | Fused F1 @ 0.5 | Fused ECE |
|---|---:|---:|---:|---:|---:|---:|---:|
| new_affected_3 (30 min) | 0.06589 | 0.05657 | +14.14% | 0.0455 | 0.3853 | 0.000 | 0.0177 |
| new_affected_6 (60 min) | 0.10621 | 0.09270 | +12.72% | 0.0723 | 0.3503 | 0.000 | 0.0463 |

- Fusion protocol: calibrator selected on cutoffs 18–42, fusion weight selected on checkpoint 54
  (weight 1.0 for both horizons), calibrator refit on 18–54, holdout checked at 66.
- Positive counts at holdout: 242 (30 min) and 409 (60 min) of 4,096 cells.
- **Interpretation:** fusion improves Brier score (probability calibration) by 12.7–14.1% versus
  the reconstruction baseline, but ranking quality is below random (ROC-AUC 0.35–0.39) and
  thresholded F1 is 0. Only `affected_now` has strong classification skill (F1 0.878, ROC-AUC
  0.901). These results do **not** support operational use of new-spread or burning-now
  probabilities. See `docs/LIMITATIONS.md`.

Artifacts: `evaluation/model_evaluation.json`, `models/blackout_logistic.metadata.json`,
`models/physics_fusion.json`, `models/blackout_logistic.joblib`.

## 4. Blank blind export validation

`fireline infer` → `outputs/blind_predictions_provisional.csv` + `.sha256`.

- 40,960 rows = 2 blind scenarios × 5 checkpoints × 4,096 cells.
- SHA-256: `050b7290c1447b651e8adfbae1b15a9b25cbe1e2c8fabe0610621b1ffa89ddbc`.
- Every row bounded in [0, 1]; invariants active ≤ affected, 30m ≤ 60m, new60 ≤ 1 − affected hold
  for all rows; keys unique; no missing or non-finite values.
- Offline inference (no network namespace) reproduces the identical SHA-256.

## 5. Strategy benchmark

Run: `fireline benchmark --all --seeds 5` (CAL01 checkpoint 42, 30 steps, seeds 2026–2030).

| Metric | Nominal none | Nominal conventional | Nominal optimized | Wind-shift none | Wind-shift conventional | Wind-shift optimized |
|---|---:|---:|---:|---:|---:|---:|
| Final affected (mean ± std) | 2971.4 ± 52.1 | 2968.2 ± 53.8 | **2868.4 ± 57.7** | 3377.8 ± 40.9 | 3377.2 ± 41.5 | **3268.4 ± 55.9** |
| Burned-area reduction vs none | — | 0.11% | **3.47%** | — | 0.02% | **3.24%** |
| Newly affected | 1760.4 | 1757.2 | 1657.4 | 2166.8 | 2166.2 | 2057.4 |
| Protected burnable cells | 918.6 | 921.8 | 1021.6 | 512.2 | 512.8 | 621.6 |
| Resource consumption (cells) | 0.0 | 137.8 | 202.0 | 0.0 | 138.4 | 192.2 |
| Travel distance (m) | 0.0 | 53,925 | 28,163 | 0.0 | 54,394 | 31,451 |
| Coordination efficiency | 0.00 | 0.00 | 0.21 | 0.00 | 0.00 | 0.16 |
| Utilization fraction | 0.00 | 0.99 | 1.00 | 0.00 | 0.99 | 0.99 |
| Containment step | not reached | not reached | not reached | not reached | not reached | not reached |
| Constraint violations | 0 | 0 | 0 | 0 | 0 | 0 |

Paired per-seed final-affected differences (strategy − none):

- Nominal optimized: −126, −125, −92, −102, −70 cells (all 5 seeds better).
- Nominal conventional: −3, −1, −7, 0, −5 cells.
- Wind-shift optimized: −179, −99, −90, −88, −91 cells (all 5 seeds better).
- Wind-shift conventional: 0, −1, 0, 0, −2 cells.

Latest rerun: 8.8 s (nominal) and 7.8 s (wind shift) for 15 strategy runs each.
Artifacts: `evaluation/strategy_benchmark_{nominal,wind_shift}.json`,
`outputs/benchmarks/benchmark_{nominal,wind_shift}_run*.csv`.

## 6. Simulation and agent tests

| Suite | Tests | What is verified |
|---|---:|---|
| `tests/data/` | existing | Safe ZIP, schema contracts, normalisation, fingerprints |
| `test_simulation.py` | 10 | Determinism, boundaries, invariants, wind direction, slope/fuel/moisture/weather, suppression, no reburn, forecast constraints, calibration growth, invalid inputs |
| `test_agents.py` | 7 | Data-driven roster (6 units, custom roster), A* path/budget, capacity, cooldown, duplicate targets, route release, non-negative capacity |
| `test_optimization.py` | 10 | Hungarian optimum, greedy fallback, terrain cost scaling, planner constraints, risk vs conventional tasking, invalid strategy, deterministic run, benchmark structure |
| `test_forecast.py` | 6 | Fusion artifact validation, holdout improvement, blind prediction contract/determinism, multiple blind checkpoints, future-packet immunity |
| `test_sensor_health.py` | 3 | Delay/conflict/staleness counts, total blackout honesty, official-data consistency |
| `test_blackout.py` | existing | Reconstruction invariants and leakage resistance |
| `test_prediction.py` | existing | Probability projection, export validation, reproducible training/export |
| `tests/backend/test_api.py` | 10 | Health/scenarios, terrain, errors, blackout/forecast invariants, job lifecycle/cache/SSE/trace, request validation, comparisons/replay, Adaption truthfulness, reports/exports, verification/package |
| **Total unit/integration/API** | **70** | All passed |

## 7. Browser end-to-end tests

Playwright (Chromium headless 136) against the local backend and Vite dev server:

- 10 page-render checks (headings, no loading stuck, no error states, no failed `/api` requests,
  no page errors; canvas visible on Terrain and BLACKOUT pages).
- Mission Control scenario/metric content check.
- Strategy page wind-shift toggle; Adaption Lab truthfulness text.
- Evaluation Center verification content and Reports Markdown rendering.
- Simulation Lab: select 6-step horizon, run experiment, wait for `completed`.

Result: **14 passed**, 0 failed.

## 8. Static analysis and dependency audit

| Check | Result |
|---|---|
| `ruff check src backend tests scripts` | All checks passed |
| `ruff format --check src backend tests scripts` | All formatted (after formatting the e2e file) |
| `eslint .` (frontend) | 0 errors, 0 warnings |
| `tsc -b` strict typecheck | Passed |
| `vite build` | Passed; main bundle ≈198.6 kB (gzip 51 kB), lazy Three.js chunk 822 kB, ECharts chunk 1,035 kB |
| `bandit -q -r src backend -x tests` | Exit 0, no findings reported |
| `pip-audit` | No known vulnerabilities found after upgrading fastapi 0.168.4, starlette 1.11.2, pyarrow 27.0.0, pytest 9.2.0 |

## 9. Offline proof

`scripts/offline_check.sh` runs inside `unshare -rn` (no network interfaces except loopback):

1. Confirms an outbound TCP connection to 1.1.1.1:80 fails.
2. Runs `fireline verify` (all 8 required checks pass).
3. Runs an optimized 6-step CAL01 simulation (final_affected = 1541 with seed 2026).
4. Runs `fireline infer` to a temporary file and confirms SHA-256 equals the repository blind
   export.
5. Runs `fireline adaption-status` (reports blocked honestly).

## 10. Verification gate

`evaluation/verification.json`: status `ok`, no failed required checks; blockers list only the
Adaption AI authentication/experiment requirement. The `adaption_ai` check is non-blocking and
`blocked`. Submission package: verification `ok`; bundle has 150 files and is about 26.8 MB
compressed (the trained Extra Trees artifact accounts for most of the Phase 2 size increase).

## 11. Adaption AI

Status: **blocked**. 0 recorded experiments, 0 completed experiments, API key not configured, SDK
not installed. No Adaption metrics are claimed.

## 12. CPU and memory performance

Measured on the workspace machine: 11th Gen Intel Core i3-1115G4 (2 cores / 4 threads),
15 GiB RAM (about 5.6 GiB available at measurement time), CPU-only (Intel UHD graphics; no CUDA).
No GPU acceleration is used or required.

| Command | Wall time | Peak child RSS (upper bound across measured CLI runs) |
|---|---:|---:|
| `fireline train` (28 engineered features, five candidate families, rolling-origin selection, calibration) | 205.8 s | not remeasured |
| `fireline infer` (10 blind scenario/checkpoint pairs + export validation) | 5.7 s | 502 MiB |
| `fireline simulate --strategy optimized --steps 30` | 5.4 s (in-process simulation 2.16 s) | ≤ 347 MB |
| `fireline simulate --strategy none --steps 30` | 2.6 s (in-process simulation 0.10 s) | ≤ 347 MB |
| `fireline verify` | 3.1 s | ≤ 347 MB |
| `fireline benchmark --all --seeds 5` (30 runs total) | 8.8 s nominal + 7.8 s wind shift (recorded in report) | — |

The Phase 2 inference result was remeasured on 22 December 2026. Memory values are peak resident
set size observed via `resource.getrusage(RUSAGE_CHILDREN)` and include Python imports
(NumPy/pandas/SciPy/scikit-learn). The optimized simulation spends most of
its time in the 6-member forecast risk provider, which is cached for 3 steps at a time.
Frontend production build (Vite 6) completed in about 14–19 s on the same machine.
