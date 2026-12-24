# Limitations and Non-Claims

FIRELINE is a hackathon prototype evaluated on a synthetic benchmark. This document lists every
known weakness so judges and users can judge the evidence fairly.

## Non-claims

- **No real-world accuracy is claimed.** The supplied problem is a synthetic benchmark; all data
  is generated. Models, simulation, and benchmarks are not validated on real wildfires.
- **No operational deployment claim.** The UI is a local demonstration and research console, not
  an emergency-management system. It has no authentication, audit logging, or multi-user access
  control and binds to loopback by default.
- **Limited Adaption AI claim.** Invent dataset generation is genuinely authenticated and
  evaluated, but Adaptive Data, AutoScientist, and MCP OAuth were not exercised. The assisted
  candidate failed the all-target promotion gate and is not deployed. The core pipeline remains
  fully independent of Adaption.
- **No official portal submission claim.** The official portal schema has not been released.
  Exports use a documented provisional schema and a configurable adapter; nothing was uploaded
  or submitted to any portal.
- **No global optimality claim.** The optimized planner is a bounded receding-horizon heuristic
  with a greedy fallback. It is not proven optimal.

## Predictive model weaknesses (measured)

From CAL01 forward holdout at checkpoint 66 (`evaluation/model_evaluation.json`):

| Target | ROC-AUC | PR-AUC | F1 @ 0.5 | Assessment |
|---|---:|---:|---:|---|
| `affected_now` | 0.9009 | 0.9505 | 0.8782 | Useful classification skill |
| `burning_now` | 0.4314 | 0.0823 | 0.0000 | Poor ranking; no positives at 0.5 threshold |
| `new_affected_3` (fused) | 0.3853 | 0.0455 | 0.0000 | Below-random ranking; low Brier only reflects low base rate |
| `new_affected_6` (fused) | 0.3503 | 0.0723 | 0.0000 | Below-random ranking; low Brier only reflects low base rate |

- Physics fusion improves Brier score by 14.1% (30 min) and 12.7% (60 min) relative to the
  reconstruction baseline, and improves expected calibration error (0.067 → 0.018 for 30 min;
  0.110 → 0.046 for 60 min). It does **not** improve discrimination; the fused probabilities are
  compressed toward the low base rate (~5.9–10% positives).
- Only one labelled scenario (`CAL01`) exists. Checkpoint 66 is a temporal holdout, not an
  independent event; no event-level generalization can be measured.
- Class imbalance is handled without resampling or class weights to preserve the probability
  prior; thresholded recall therefore collapses on imbalanced targets.
- The fusion weight grid selected weight 1.0 (pure calibrated physics) on validation checkpoint
  54; the calibrator was then refit on 18–54. Hyperparameters were not tuned on the holdout.
- `affected_now` uses logistic regression on reconstructed features from packets available at the
  cutoff; reconstruction quality depends on sensor coverage (68.4% of cells observed at CAL01
  step 42, 1,294 blackout cells).

## Simulation and physics limits

- The spread kernel is a single logistic transition model fitted from 12,000 historical
  transition rows. It ignores ember spotting, crown-fire transition, suppression effects on
  weather, and diurnal fuel moisture dynamics.
- Environment effects (humidity/temperature) and land-cover factors multiply the neighbour
  ignition probability outside the fitted logit, a design choice that is not separately
  validated against observations.
- Fuel-density and fuel-moisture missing values are filled with documented constants; this can
  distort local spread in cells where the original data was absent.
- Calibration was checked on CAL01 growth (42 → 54 within ~5% in development measurement;
  unit test tolerance 15% for a single seed; 54 → 66 within ~4.7%). These are single-scenario,
  single-seed checks.
- Physics forecasts are uncalibrated Monte Carlo frequencies; recalibration is fitted on CAL01
  only. Forecasts are conditioned on reconstructed state and reference weather, not on future
  observations.

## Benchmark limits

- The optimized strategy reduces final affected area by only 3.47% (nominal) and 3.24%
  (wind-shift) versus no intervention. Absolute numbers remain near 2,868–3,268 affected cells.
- **No strategy achieved containment** within the 30-step horizon.
- Coordination efficiency is low (0.21 nominal, 0.16 wind-shift): most treated cells are later
  reached by fire.
- The conventional baseline is deliberately simple (reactive nearest-unit tasking); it is not a
  tuned professional firefighting doctrine.
- Benchmark results are for CAL01 checkpoint 42 with five seeds (2026–2030) and one synthetic
  wind-shift perturbation (270° at 12 m/s at step 12). They do not cover all cutoffs, weather
  regimes, or blackout experiments.
- The solver's time-budget check happens after the Hungarian solve completes; the greedy fallback
  triggers only when the solve is slow or raises. With ≤6 units this is fast in practice.
- The benchmark uses `initial_mode="truth"` for CAL01 development runs; blind scenario runs must
  use reconstructed state (enforced by the API and CLI). Reconstruction error is not propagated
  into benchmark error bars.

## System and backend limits

- Simulation jobs and their results live in memory; restarting the backend clears job history.
- The backend reads precomputed artifacts and does not train or preprocess on demand.
- No database is used; state is local files with SHA-256 fingerprints.
- No authentication or TLS: intended for `127.0.0.1` local demonstration only.
- Frontend bundle sizes are large for the ECharts (~1 MB) and Three.js (~822 kB) chunks; the
  3D terrain view is optional and lazy-loaded, and ECharts is the main charting library.
- FastAPI/Starlette upgraded to current versions; test client emits a deprecation warning about
  using `httpx` instead of `httpx2`. Tests pass; this is a tooling warning only.
- Browser end-to-end tests need a local Chromium download (`playwright install chromium`) and
  running dev servers; otherwise they skip.

## Adaption AI limitations

- Authentication, Invent estimation/execution, artifact download, and local validation are
  verified. The credential remains local and is never returned to the browser.
- The official documentation describes language-model instruction/preference training and
  dataset workflows; it does not establish a native tabular wildfire-classifier workflow.
  FIRELINE therefore will not describe AutoScientist as training its local predictor.
- Synthetic data is quarantined under `datasets/synthetic/adaption/`; 25 accepted rows are too
  small to establish general improvement, and five invalid rows demonstrate the need for local
  validation.
- Available account balance is provider-reported and time-sensitive. FIRELINE records the last
  sanitized check rather than claiming a permanently current value.

## Data and schema limits

- Official portal submission schema is unavailable; the provisional CSV header may need to be
  remapped through `configs/submission_schema.json` and `src/fireline/export_schema.py`.
- `thermal_packets` and `weather_packets` contain many delayed and out-of-order packets; sensor
  reliability weights are heuristic (quality × agreement × diversity × age) and not learned.
- Dataset duplicates are removed deterministically by keeping the first occurrence; no
  fuzzy-record linkage is attempted.
