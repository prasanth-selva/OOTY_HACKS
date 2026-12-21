# Requirements Traceability

This register maps the authoritative requirements in `PS1_1.pdf` (FIRELINE)
and `PS1_THE_BLACKOUT_Participant_Release.pdf` (BLACKOUT) to intended
implementation and objective evidence. The owner brief adds detail, but does
not override either PDF. `Planned` means no implementation evidence exists
yet; a row becomes `Implemented` only after its listed test or artifact has
been generated and inspected.

## FIRELINE mission

| ID | Official requirement | Planned implementation | Planned verification / evidence | Status |
|---|---|---|---|---|
| FL-01 | Model, predict, and visualize propagation across complex terrain | `intelligence/simulation`, `intelligence/prediction`, Canvas grid UI | Simulation invariant tests, forecast metrics, browser map test | Planned |
| FL-02 | Integrate physics simulation, predictive AI, multi-agent coordination, and resource optimization | Independent scientific modules composed by a shared scenario service | End-to-end scenario test and architecture report | Planned |
| FL-03 | Identify vulnerable regions and forecast fire progression | Cell-level risk features and calibrated forecast service | CAL01 group-aware metrics and 30/60-minute forecast artifacts | Planned |
| FL-04 | Dynamically coordinate simulated firefighting operations | Unit state machines and receding-horizon assignments | Movement, capacity, cooldown, and reassignment tests | Planned |
| FL-05 | Process provided multi-source data and address inconsistencies | Safe archive ingestion, schema contracts, normalization and quality report | `tests/data/`, processed metadata, dataset quality JSON | Planned |
| FL-06 | Preprocess missing, duplicate, inconsistent, and heterogeneous data | Sentinel-to-null conversion, deterministic deduplication, unit normalization | Exact anomaly counts before/after processing | Planned |
| FL-07 | Perform feature engineering and spatial-temporal integration | Cell/time feature builder with wind vectors, terrain and observation age | Feature-schema and checkpoint isolation tests | Planned |
| FL-08 | Estimate ignition probabilities, propagation patterns, and vulnerable regions under changing conditions | Historical, logistic and tree baselines selected by validation evidence | Brier, log loss, PR-AUC, calibration and ablation reports | Planned |
| FL-09 | Physics must consider elevation, slope, vegetation density, moisture, wind direction, and weather | Seeded cellular spread kernel using normalized terrain/weather fields | Directional-wind, slope, moisture, fuel and extinction tests | Planned |
| FL-10 | Coordinate multiple units subject to movement, capacity, and cooldown | Data-driven unit loader and explicit unit state transitions | Tests for all six supplied units and every constraint | Planned |
| FL-11 | Prioritize high-risk regions and optimize limited resources | Greedy baseline plus bounded uncertainty-aware assignment with fallback | Common-random-number strategy benchmark and violation count | Planned |
| FL-12 | Visualize progression, predicted risk, unit movement, and containment | Typed API plus a shared 64 x 64 Canvas renderer and working timeline | Playwright navigation, map, timeline and control tests | Planned |
| FL-13 | Compare baseline and optimized intervention under identical conditions | No-action, conventional and adaptive strategies share scenario and seeds | Multi-seed comparison CSV/JSON with variability | Planned |
| FL-14 | Measure burned area, containment time, resource use, and travel distance | Benchmark accumulator and report exporter | Metric definitions plus reproducibility test | Planned |
| FL-15 | Use the original 64 x 64 grid at 100 m resolution and 10-minute intervals | Grid constants validated against cell IDs and checkpoints | 4,096-cell coverage, coordinate and horizon tests | Specified by data; implementation planned |
| FL-16 | Use limited resources and mandatory core simulation datasets | Load terrain, weather, transitions, and resources from the archive | Provenance manifest and no-hardcoded-resource-count test | Planned |
| FL-17 | Core simulation must work without continuous internet; software only | Local files, serialized local artifacts and offline CLI | Network-disabled offline smoke test | Planned |
| FL-18 | Deliver functional platform, reproducible pipeline, interactive UI, quantitative comparison, source and technical docs | CLI, FastAPI app, React app, locked dependencies and reports | Delivery manifest and clean-machine runbook | Planned |

## BLACKOUT bonus mission

| ID | Official requirement | Planned implementation | Planned verification / evidence | Status |
|---|---|---|---|---|
| BO-01 | Reconstruct hidden fire state from incomplete and conflicting observations | Reliability-weighted temporal/spatial fusion | CAL01 reconstruction metrics and conflict/missingness tests | Planned |
| BO-02 | Detect and manage unreliable multi-source data under changing conditions | Plausibility filters, age/agreement reliability and uncertainty layers | Source reliability report and anomaly-injection tests | Planned |
| BO-03 | Estimate cell-level active, affected, new-30-minute, and new-60-minute probabilities | Four-target predictor with logical projection | Export validator for bounds and cross-target invariants | Planned |
| BO-04 | Optimize containment under uncertainty and existing resource constraints | Risk objective includes uncertainty and uses the unchanged resource model | Uncertainty-aware strategy benchmark and constraint tests | Planned |
| BO-05 | Retain 64 x 64 grid, 100 m cells, and 10-minute simulation interval | One shared grid/time contract | Grid/horizon contract tests | Specified by data; implementation planned |
| BO-06 | Use labelled CAL01 for development | Training/evaluation policy accepts only `split=calibration` truth | Blind-isolation test and model provenance metadata | Planned |
| BO-07 | Process BLIND01 and BLIND02 at supplied checkpoints | Checkpoint-driven inference CLI | 2 scenarios x 5 checkpoints x 4,096 cells = 40,960 rows | Planned |
| BO-08 | At checkpoint T, use only packets with `available_step <= T` | Central arrival-time view used by every reconstruction/feature path | Future-packet sentinel tests for thermal and weather data | Planned |
| BO-09 | Interpret `event_step` as measurement time and `available_step` as arrival time | Preserve both fields; filter by arrival and calculate event age | Delayed/out-of-order packet unit tests | Planned |
| BO-10 | Existing firefighting units and constraints remain unchanged | Use `core_reference/resources.csv` without inferred capabilities | Resource fingerprint and per-unit contract tests | Planned |
| BO-11 | Core execution must function offline | Local inference/simulation/export path | Offline inference smoke test | Planned |
| BO-12 | “Newly affected” means unaffected at checkpoint and affected within horizon | Conditional new-spread target semantics and probability projection | CAL01 target-semantic and monotonic-horizon tests | Planned |
| BO-13 | Treat the supplied task as a synthetic benchmark | Scope statements in UI, reports, metadata and exports | Claim audit; no real-world-accuracy wording | Planned |

## Competition integrity and evidence gates

| Gate | Evidence required before completion can be claimed | Current state |
|---|---|---|
| Data | Original files fingerprinted; safe extraction and quality report pass | Source fingerprints recorded; pipeline not implemented |
| Predictive AI | Actual CAL01 validation report and persisted metadata | Not run |
| Blind inference | Complete, valid BLIND01/BLIND02 checkpoint export | Not generated |
| Simulation | Determinism and physical/state invariant tests pass | Not implemented |
| Resources | No movement, capacity, cooldown, or assignment violations | Not implemented |
| Strategy | Measured common-seed comparison with variability | Not run |
| Adaption AI | Authenticated run/export identifiers and local comparison evidence | Blocked; see `docs/ADAPTION_AI_INTEGRATION.md` |
| Full stack | Typed API tests, strict frontend build and browser tests pass | Not implemented |
| Security/offline | Source/dependency audits and offline smoke tests recorded | Not run |

