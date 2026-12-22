# Predictive Intelligence Methodology

## Integrity boundary

Only CAL01 labels are authorized for development. BLIND01 and BLIND02 are inference-only. Every
checkpoint feature is built after applying both `available_step <= T` and `event_step <= T`.
Checkpoint 66 was inspected during the first implementation, so it is now reported as regression
evidence rather than a pristine holdout.

## Feature system

The deployed schema combines terrain, land cover, reliability-weighted thermal reconstruction,
observation age, source disagreement, coverage, uncertainty, weather, and circular wind encoding
with a leakage-safe spatial propagation layer:

- distance/direction from the catalogued ignition cell;
- radial speed and front-phase residuals;
- active and affected density at radii 1, 2, and 4;
- distance to active and cumulative evidence;
- wind-aligned and cross-wind neighboring activity;
- elevation gradients and outward slope;
- fuel continuity, moisture neighborhoods, and outward moisture gradient.

The feature function accepts no labels and is used unchanged for CAL01 and blind inference.
Numeric missing values are imputed inside each fitted pipeline; land cover is one-hot encoded.

## Rolling-origin development

Random cell splitting is prohibited. Fixed development folds are:

| Training checkpoints | Validation checkpoint |
|---|---:|
| 18 | 30 |
| 18, 30 | 42 |
| 18, 30, 42 | 54 |

Candidates are logistic regression, Random Forest, Extra Trees, HistGradientBoosting, and XGBoost
CPU with two workers. Each candidate receives the same features and folds. Monotone isotonic
calibration is cross-fitted by leaving out one validation checkpoint at a time; it cannot reverse
rankings. Final calibration is fitted to all rolling out-of-fold predictions.

Weak targets select the highest rolling PR-AUC among candidates with non-negative Brier skill and
ROC-AUC >= 0.5. Cumulative state selects minimum rolling calibrated Brier among admissible models.
Operating thresholds maximize F1 only on rolling development predictions. Official CSV outputs
remain probabilities; thresholds are UI/decision evidence only.

Checkpoint 66 is then evaluated once with a model trained through checkpoint 54. After recording
those metrics, the deployment estimator is fitted to all CAL01 checkpoints. The deployment
calibrator may use the checkpoint-66 rolling prediction, but that result is never presented as an
independent evaluation.

## Selected models and measured evidence

Extra Trees is selected for all targets. Checkpoint-66 results are explicitly previously inspected:

| Target | Brier | PR-AUC | ROC-AUC | Precision | Recall | F1 | Threshold |
|---|---:|---:|---:|---:|---:|---:|---:|
| Active | 0.0830 | 0.1905 | 0.7414 | 0.186 | 0.661 | 0.291 | 0.190 |
| Cumulative | 0.0610 | 0.9853 | 0.9692 | 0.951 | 0.934 | 0.943 | 0.508 |
| New 30m | 0.0554 | 0.0858 | 0.6450 | 0.079 | 0.806 | 0.144 | 0.069 |
| New 60m | 0.0824 | 0.2345 | 0.7999 | 0.209 | 0.895 | 0.338 | 0.182 |

Full candidate/fold metrics, Brier skill, calibration curves, precision-recall curves, confusion
matrices, thresholds, and runtimes are in `evaluation/model_evaluation.json` and
`experiments/scientific_optimization/ledger.json`.

## Physics fusion

The original fusion selected weight 1.0 for calibrated physics using Brier alone, which removed ML
ranking skill. Fusion selection now compares calibrated physics with the selected ML probability at
development checkpoint 54. A candidate weight must retain at least 98% of ML PR-AUC and ROC-AUC;
among admissible weights, minimum Brier wins. The resulting physics weight is **0.0** for both
horizons. This is an evidence-based disabled component, not a hidden failure. Physics remains in
the simulator and containment risk provider.

## Artifact controls

The Joblib model is loaded only from the fixed local path after SHA-256 verification against
metadata. The bundle records feature schema, candidate selection, thresholds, monotone
calibrators, random seed, authorized scenarios, and archive fingerprint. Uploaded serialized
models are never accepted.

## Limitations

- One labelled scenario cannot establish fire-event generalization.
- Checkpoint 66 is not independent after prior inspection.
- Rare-target precision remains modest despite useful discrimination and recall.
- The portal schema remains provisional.
- Results apply only to this synthetic benchmark, not operational wildfire prediction.
