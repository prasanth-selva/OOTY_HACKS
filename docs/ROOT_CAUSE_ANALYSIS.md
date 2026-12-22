# Scientific Performance Root-Cause Analysis

## Scope and evaluation status

This investigation uses only authorized CAL01 labels and availability-safe observations. BLIND01
and BLIND02 outcomes do not exist and were not used. Checkpoint 66 had already been inspected
before this optimization phase, so all feature/model/fusion/threshold selection uses rolling
development origins at checkpoints 30, 42, and 54. Checkpoint 66 is reported only as transparent
regression evidence, not as a pristine generalization estimate.

The frozen pre-optimization state is local commit `cd2bc75`, tag `phase2-pre-optimization`, with
checksums and metrics in `evaluation/baselines/pre_optimization_manifest.json`.

## Checks performed

| Potential defect | Finding |
|---|---|
| Target definitions | Correct: active, cumulative, new within 3 steps, new within 6 steps. |
| Positive-class indexing | Correct and regression-tested: every estimator has `classes_ == [0, 1]`; column 1 is used. |
| Coordinates and grid | Correct: `cell_index = row * 64 + column`, coordinates align to the official 100 m grid. |
| Scenario/checkpoint joins | One-to-one on scenario, cutoff, and cell; 4,096 rows per checkpoint. |
| Event vs arrival time | Both `event_step <= T` and `available_step <= T` are enforced before aggregation. |
| Feature/label alignment | Correct one-to-one merge; engineered feature functions accept no truth columns. |
| Wind convention | Meteorological wind-from is converted to the opposite wind-to vector; directional tests pass. |
| Forecast horizon | Correctly uses 3 and 6 ten-minute steps. |
| Fusion weight | Defect in objective: weight 1.0 removed all ML discrimination because selection minimized Brier only. |
| Default threshold | Defect in evaluation: 0.5 was unsuitable for rare targets and produced zero F1. |

## Root causes

1. **Moving-front representation was absent.** The baseline linear model had absolute `x/y` and
   cutoff but no distance from the official ignition cell, radial propagation phase, or nonlinear
   interaction. The true active front moves from a mean radius of about 7.8 cells at checkpoint 18
   to 30.1 cells at checkpoint 66.
2. **Sparse thermal evidence becomes stale behind the front.** Reconstruction active ROC-AUC
   declines from 0.663 at checkpoint 18 to 0.439 at checkpoint 66. For new 60-minute spread it
   declines from 0.585 to 0.384. The prior model relied heavily on this increasingly anti-correlated
   evidence.
3. **The model family could not express a ring-shaped front.** Logistic regression improved after
   adding propagation phase, but Extra Trees consistently ranked the nonlinear weak targets better
   under rolling-origin validation.
4. **A fixed 0.5 threshold hid useful ranking skill.** Positive prevalences are only 5.9% for new
   30-minute spread and 10.0% for new 60-minute spread at checkpoint 66. Thresholds are now chosen
   from pooled rolling development predictions, while probability outputs remain calibrated.
5. **Physics fusion optimized only a proper score.** Calibrated physics improved Brier but had
   ROC-AUC below 0.5. A fusion weight of 1.0 therefore discarded the improved ML ranking. Fusion
   now requires at least 98% retention of ML PR-AUC and ROC-AUC as well as Brier improvement; the
   measured admissible weight is 0.0 for both horizons.

Plots:

- [Reconstruction discrimination by checkpoint](../evaluation/plots/reconstruction_auc_by_cutoff.svg)
- [Positive-class radius by checkpoint](../evaluation/plots/front_radius_by_cutoff.svg)

Machine-readable diagnostics: `evaluation/root_cause_diagnostics.json`.

## Features added

- Ignition distance, direction, normalized radial speed, and two front-phase residuals.
- Active/affected neighborhood densities at radii 1, 2, and 4.
- Thermal and sensor-coverage density.
- Distance to active and cumulative evidence.
- Wind-aligned and cross-wind neighboring activity using the meteorological convention.
- Elevation gradients, outward slope, fuel continuity, local moisture, and outward moisture
  gradient.
- Existing reliability, conflict, observation age, uncertainty, terrain, and weather features are
  retained.

Every feature is computed from official static data, the scenario catalog, and packets available
at the checkpoint. No truth label enters inference features.

## Model experiments

Fixed candidates were logistic regression, Random Forest, Extra Trees, HistGradientBoosting, and
XGBoost CPU. Each candidate was evaluated at rolling origins 30, 42, and 54. Monotone isotonic
calibration was cross-fitted by checkpoint. Weak targets select maximum PR-AUC subject to
non-negative Brier skill and ROC-AUC >= 0.5; cumulative state selects minimum calibrated Brier.
Extra Trees won for all four targets. Complete fold metrics, runtimes, failures, and decisions are
in `experiments/scientific_optimization/ledger.json`.

## Before versus after at checkpoint 66

Checkpoint 66 is previously inspected regression evidence.

| Target | Brier before → after | PR-AUC before → after | ROC-AUC before → after | F1 before → after | Development threshold |
|---|---:|---:|---:|---:|---:|
| Active burning | 0.0962 → 0.0830 | 0.0823 → 0.1905 | 0.4314 → 0.7414 | 0.000 → 0.291 | 0.190 |
| Cumulative affected | 0.1203 → 0.0610 | 0.9505 → 0.9853 | 0.9009 → 0.9692 | 0.878 → 0.943 | 0.508 |
| New affected, 30 min | 0.0566 → 0.0554 | 0.0455 → 0.0858 | 0.3853 → 0.6450 | 0.000 → 0.144 | 0.069 |
| New affected, 60 min | 0.0927 → 0.0824 | 0.0723 → 0.2345 | 0.3503 → 0.7999 | 0.000 → 0.338 | 0.182 |

## Containment investigation

Three single-hypothesis planner variants were measured with the same five seeds and conditions:

| Variant | Affected-area reduction | Coordination efficiency | Decision |
|---|---:|---:|---|
| Frozen baseline | 3.47% | 0.214 | Retained |
| Perimeter-first | 3.14% | 0.309 | Rejected: damage regression |
| Hybrid active/perimeter | 3.06% | 0.288 | Rejected: damage regression |
| Capacity-aware sectors | 3.14% | 0.232 | Rejected: damage regression |

All variants had zero operational constraint violations. The experiments show a genuine tradeoff:
with only 59 cells of deployment capacity against a roughly 3,000-cell final fire, diverting
capacity from active-source extinction to treatments that remain protected increases the reported
coordination metric but worsens total damage. The baseline planner is therefore retained; forced
containment or modified resource capacities would be scientifically dishonest.

## Remaining limitations

- One labelled fire scenario cannot establish independent event-level generalization.
- Checkpoint 66 is regression evidence, not a pristine holdout.
- The selected spatial phase features exploit the official known ignition cell and may need
  recalibration for scenarios with different propagation regimes.
- Physics still contributes no admissible predictive fusion weight under the current development
  criteria; it remains useful for simulation and containment risk forecasts.
- Adaption AI remains blocked pending owner authentication and a genuine experiment.
