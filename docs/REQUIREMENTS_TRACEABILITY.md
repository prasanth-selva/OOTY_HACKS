# Requirements Traceability

This register maps the authoritative requirements in `PS1_1.pdf` (FIRELINE) and
`PS1_THE_BLACKOUT_Participant_Release.pdf` (BLACKOUT) to implemented code and objective evidence
generated in this workspace. Status meanings:

- **Implemented** — code exists, a listed check/artifact was generated and inspected, and no
  blocking failure exists. Known weaknesses are recorded in `docs/LIMITATIONS.md`.
- **Implemented (provisional)** — implemented with a documented external dependency not yet
  available.
- **Blocked** — cannot be completed or claimed without owner action.

## FIRELINE mission

| ID | Official requirement | Implementation | Verification / evidence | Status |
|---|---|---|---|---|
| FL-01 | Model, predict, and visualize propagation across complex terrain | `intelligence/simulation.py`, `world.py`, `prediction.py`, `forecast.py`, Canvas UI | `test_simulation.py` (10), `test_forecast.py` (6), Playwright page checks, `docs/PHYSICS_SIMULATION.md` | Implemented |
| FL-02 | Integrate physics simulation, predictive AI, multi-agent coordination, and resource optimization | Shared services in `backend/services/`, CLI pipeline, one grid/time contract | 10 API tests, `fireline verify` status ok, `docs/ARCHITECTURE.md` | Implemented |
| FL-03 | Identify vulnerable regions and forecast fire progression | Cell risk layers, 30/60-min spread forecasts, vulnerable-cell summaries | `evaluation/model_evaluation.json`, API `/forecast`, Predictive Intelligence page. Discrimination weak for 3 targets (documented) | Implemented |
| FL-04 | Dynamically coordinate simulated firefighting operations | `agents.py` unit state machine, receding-horizon planner, replanning | `test_agents.py` (7), `test_optimization.py` (10), replay UI | Implemented |
| FL-05 | Process provided multi-source data and address inconsistencies | Safe ZIP ingestion, schema contracts, normalisation, quality reports | `tests/data/`, `datasets/metadata/generated/`, processed table fingerprints | Implemented |
| FL-06 | Preprocess missing, duplicate, inconsistent, and heterogeneous data | Sentinel-to-null, deterministic dedup, unit normalisation, count reporting | 103,005 raw → 101,235 processed rows; anomaly counts in `EVALUATION_RESULTS.md` | Implemented |
| FL-07 | Perform feature engineering and spatial-temporal integration | `prediction.build_feature_frame` + reconstruction features (29 features incl. wind sin/cos) | Feature schema in model metadata, `model_evaluation.json`, future-packet immunity test | Implemented |
| FL-08 | Estimate ignition probabilities, propagation patterns, and vulnerable regions under changing conditions | History, logistic, physics kernel, and physics–ML fusion compared by validation | Brier/log loss/PR-AUC/ROC-AUC/ECE table in `ML_METHODOLOGY.md`; holdout 66 | Implemented |
| FL-09 | Physics must consider elevation, slope, vegetation density, moisture, wind direction, and weather | Seeded cellular kernel with directional slope, wind projection, fuel, moisture, land cover, env factors | `test_slope_fuel_moisture_and_weather_change_ignition_probability`, `test_wind_direction_steers_spread`, fit from 12,000 transition rows | Implemented |
| FL-10 | Coordinate multiple units subject to movement, capacity, and cooldown | `agents.py` unit loader, A* movement, capacity/cooldown state machine, violation audit | `test_agents.py` (6-unit roster, custom roster, budget, cooldown, duplicates) | Implemented |
| FL-11 | Prioritize high-risk regions and optimize limited resources | Dijkstra cost maps, risk + active value, uncertainty bonus, Hungarian solver with greedy fallback | `test_optimization.py`, benchmark: optimized −3.47% nominal / −3.24% wind shift, 0 violations | Implemented |
| FL-12 | Visualize progression, predicted risk, unit movement, and containment | Typed API + shared Canvas renderer + timeline + 10 pages | 14 Playwright tests + manual snapshot inspection of Mission Control and Containment Ops | Implemented |
| FL-13 | Compare baseline and optimized intervention under identical conditions | `benchmark.py` common random numbers; none vs conventional vs optimized | `evaluation/strategy_benchmark_{nominal,wind_shift}.json`, paired per-seed table | Implemented |
| FL-14 | Measure burned area, containment time, resource use, and travel distance | Benchmark accumulator + JSON/CSV exporters + UI | Metric definitions in `RESOURCE_OPTIMIZATION.md`; deterministic run test; measured values in `EVALUATION_RESULTS.md` | Implemented |
| FL-15 | Use the original 64 × 64 grid at 100 m resolution and 10-minute intervals | Shared constants in `world.py`; validation rejects misaligned grids | 4,096-cell coverage checks; grid constants in API/OpenAPI payloads; horizon checks | Implemented |
| FL-16 | Use limited resources and mandatory core simulation datasets | Units loaded from `core_reference/resources.csv`; terrain/weather/transitions loaded from archive | `test_resources_are_loaded_from_supplied_table`, `test_unit_count_is_not_hardcoded`, model metadata fingerprints | Implemented |
| FL-17 | Core simulation must work without continuous internet; software only | Local files, serialized artifacts, offline CLI, loopback backend | `scripts/offline_check.sh` inside `unshare -rn`: network blocked, verify + simulate + infer succeed, export hash matches | Implemented |
| FL-18 | Deliver functional platform, reproducible pipeline, interactive UI, quantitative comparison, source and technical docs | CLI, FastAPI backend, React UI, locked deps, scripts, technical docs | 71 unit/API tests + 24 live browser tests, `verify.sh`, submission bundle, `docs/JUDGE_DEMO_GUIDE.md` | Implemented |

## BLACKOUT bonus mission

| ID | Official requirement | Implementation | Verification / evidence | Status |
|---|---|---|---|---|
| BO-01 | Reconstruct hidden fire state from incomplete and conflicting observations | `blackout.reconstruct_checkpoint` reliability-weighted temporal/spatial fusion | `test_blackout.py`, `test_sensor_health.py`, CAL01/ BLIND01 overview | Implemented |
| BO-02 | Detect and manage unreliable multi-source data under changing conditions | Plausibility filters, age/agreement/diversity reliability, conflict/coverage/uncertainty layers | `sensor_health.py` counts, `test_sensor_health_counts_delays_conflicts_and_blackout`, BLACKOUT page | Implemented |
| BO-03 | Estimate cell-level active, affected, new-30-minute, and new-60-minute probabilities | Four-target prediction with physics fusion and logical projection | Export validator; `test_blind_predictions_obey_contract_and_are_deterministic`; weak discrimination documented | Implemented |
| BO-04 | Optimize containment under uncertainty and existing resource constraints | Risk value uses forecast risk and uncertainty bonus; unchanged resource model | `test_planners_react_to_risk_and_active_fire`, wind-shift benchmark, 0 violations | Implemented |
| BO-05 | Retain 64 × 64 grid, 100 m cells, and 10-minute simulation interval | Single shared grid/time contract (`GRID_SIZE=64`, `CELL_SIZE_M=100`, `STEP_MINUTES=10`) | API/terrain/export tests; 40,960 = 2×5×4,096 rows | Implemented |
| BO-06 | Use labelled CAL01 for development | Training/selection reads CAL01 truth only; provenance metadata + SHA checks | `test_training_serialization_and_blind_export_are_reproducible`, metadata `authorized_training_scenarios: ["CAL01"]` | Implemented |
| BO-07 | Process BLIND01 and BLIND02 at supplied checkpoints | `fireline infer`, `/api/forecast/{id}/{step}` | 40,960-row CSV + sidecar, 40961 lines checked in API test | Implemented |
| BO-08 | At checkpoint T, use only packets with `available_step <= T` | Central `available_at_checkpoint` gate used by reconstruction and features | Future thermal/weather packet injection tests for reconstruction and `predict_checkpoint` | Implemented |
| BO-09 | Interpret `event_step` as measurement time and `available_step` as arrival time | Both fields preserved; filter by arrival, compute `age_steps` and `delay_steps` | `test_sensor_health.py` (delay/staleness), `test_blackout.py` | Implemented |
| BO-10 | Existing firefighting units and constraints remain unchanged | Loaded from `core_reference/resources.csv`; no inferred capabilities | `test_resources_are_loaded_from_supplied_table`: IDs, start cells, speeds, capacities, cooldowns match table | Implemented |
| BO-11 | Core execution must function offline | Local inference/simulation/export paths | `offline_check.sh` in no-network namespace: verify, simulate, infer (hash matches repository export), adaption-status | Implemented |
| BO-12 | “Newly affected” means unaffected at checkpoint and affected within horizon | Conditional new-spread targets; projection and fusion recalibrator | `test_probability_projection_enforces_official_logic`, forecast invariants, export validation | Implemented |
| BO-13 | Treat the supplied task as a synthetic benchmark | Scope statements in UI footer, docs, model metadata, exports, README | Readme/LIMITATIONS/UI "Synthetic benchmark only" text; no real-world accuracy claimed | Implemented |

## Competition integrity and evidence gates

| Gate | Evidence required | Current state |
|---|---|---|
| Data | Original files fingerprinted; safe extraction and quality report pass | Pass — 10 tables, SHA-256 fingerprints, data_integrity check pass |
| Predictive AI | Actual CAL01 validation report and persisted metadata | Pass with documented weakness — holdout 66 metrics saved; strong skill only for `affected_now` |
| Blind inference | Complete, valid BLIND01/BLIND02 checkpoint export | Pass — 40,960 rows validated, SHA-256 sidecar; official schema provisional |
| Simulation | Determinism and physical/state invariant tests pass | Pass — 10 simulation tests |
| Resources | No movement, capacity, cooldown, or assignment violations | Pass — 0 violations across all benchmark runs; 7 agent tests |
| Strategy | Measured common-seed comparison with variability | Pass — 5 seeds × 3 strategies × 2 weather modes; JSON/CSV exported |
| Adaption AI | Authenticated run/export identifiers and local comparison evidence | Pass with neutral result — authenticated Invent run `0008ecbc-4c46-446e-8388-dbdb68b510fb`, 25/30 accepted, 4 credits total, candidate rejected; Phase 2 retained |
| Full stack | Typed API tests, strict frontend build, browser tests | Pass — 10 API tests, typecheck/lint/build clean, 14 Playwright tests |
| Security/offline | Source/dependency audits and offline smoke tests recorded | Pass — ruff clean, bandit no findings, pip-audit no known vulnerabilities, offline check hash match |
| Official submission schema | Official portal column/layout specification | **Not released** — provisional schema + adapter documented in `SUBMISSION_GUIDE.md` |
| Portal submission | Uploaded submission accepted by portal | **Not performed** — owner action; nothing uploaded |
