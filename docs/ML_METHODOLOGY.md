# Predictive Intelligence Methodology

## Scope and integrity boundary

The predictive layer is a synthetic-benchmark model, not a claim of real-world wildfire accuracy.
Only the supplied `CAL01` labels are used for fitting or selection. `BLIND01` and `BLIND02` are
loaded only after the final models have been fitted, for inference. Every checkpoint feature frame
is reconstructed after filtering both thermal and weather packets to `available_step <= T` and
`event_step <= T`.

## Features

The model combines normalized terrain, land cover, sensor reconstruction, observation age,
source agreement, reliability, coverage, uncertainty, neighboring observation density, and
availability-safe weather summaries. Wind direction is represented by sine and cosine rather than
as a linear degree value. Numeric missing values are median-imputed inside the fitted pipeline;
land cover is one-hot encoded with unknown-category handling.

## Validation and model selection

Random row splitting would leak spatial and temporal correlations. The implemented evaluation is
a forward checkpoint holdout: CAL01 checkpoints 18, 30, 42 and 54 train the validation model, and
checkpoint 66 is held out. Logistic regression is compared to the evidence-derived reconstruction
baseline using the same rows. Selection uses Brier score because the required outputs are
probabilities. Logistic regression is selected for active and cumulative state. The reconstruction
baseline is narrowly selected for both new-spread horizons; the logistic models are still persisted
for auditability. Logistic models are refitted on all five CAL01 checkpoints only after selection.

No class weights or resampling are used because either would change the probability prior without
an independent calibration set. Results show that thresholded recall is weak for three imbalanced
targets even where Brier score improves; this limitation is retained rather than hidden.

After validation and selection on checkpoints 18–54, the final logistic models are refitted on all
five CAL01 checkpoints (including 66) for deployment. Holdout metrics in the tables are from the
validation models that never saw checkpoint 66. The physics-fusion calibrators, by contrast, are
fitted only on checkpoints 18–54 and never refit on 66.

## Actual checkpoint-66 validation

| Target | Selected predictor | Brier | Log loss | PR-AUC | ROC-AUC | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Active burning | Logistic | 0.09617 | 0.35239 | 0.08229 | 0.43143 | 0.00000 | 0.00000 | 0.00000 |
| Cumulative affected | Logistic | 0.12030 | 0.38469 | 0.95054 | 0.90092 | 0.91033 | 0.84829 | 0.87821 |
| New affected, 30 min | Reconstruction baseline | 0.06589 | 0.57086 | 0.04431 | 0.39021 | 0.00000 | 0.00000 | 0.00000 |
| New affected, 60 min | Reconstruction baseline | 0.10621 | 0.70828 | 0.07370 | 0.38351 | 0.00000 | 0.00000 | 0.00000 |

The machine-readable report at `evaluation/model_evaluation.json` also includes ECE, confusion
matrices, positive counts, reconstruction-baseline metrics and the exact temporal split. Model
metadata records the feature schema, archive fingerprint, seed, feature coefficients and model
fingerprint.

## Physics–ML fusion for new-spread targets

`forecast.py` produces Monte Carlo physics probabilities for `new_30m` and `new_60m` from the
reconstructed state at each CAL01 checkpoint (24 members, horizon 6 steps, seed 777, spread bias
0.0). Protocol:

1. Fit a two-parameter logistic recalibrator on `logit(physics probability)` using checkpoints
   18, 30, 42; select the calibrator on checkpoint 54.
2. Select a fusion weight on the physics probability from a fixed grid on checkpoint 54
   (weight 0.0 = reconstruction baseline, 1.0 = calibrated physics). Selected weight is **1.0**
   for both horizons.
3. Refit the calibrator on checkpoints 18, 30, 42, 54.
4. Evaluate on checkpoint 66 (never used for fitting or selection).

Deployed fusion results at holdout checkpoint 66:

| Target | Reconstruction baseline Brier | Fused Brier | Brier improvement | Fused PR-AUC | Fused ROC-AUC | Fused F1 @ 0.5 | Fused ECE | Positives |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `new_affected_3` | 0.06589 | 0.05657 | +14.14% | 0.0455 | 0.3853 | 0.000 | 0.0177 | 242 / 4,096 |
| `new_affected_6` | 0.10621 | 0.09270 | +12.72% | 0.0723 | 0.3503 | 0.000 | 0.0463 | 409 / 4,096 |

Raw physics frequencies before recalibration were severely overconfident (Brier 0.135 for 30 min
and 0.358 for 60 min). Recalibration fixes the probability scale (Brier and ECE improve), but the
ranking is still worse than random (ROC-AUC 0.35–0.39) and no cell crosses the 0.5 threshold.
The deployed export therefore uses fused probabilities for new spread, while active/affected keep
the validation-selected predictors (`burning_now` and `affected_now` = logistic). This is reported
as a **partially successful calibration experiment with weak discrimination**, not as an accuracy
win.

Inference loads only the fixed local artifact created by `fireline train`, after verifying its
SHA-256 against the adjacent metadata. Uploaded or caller-supplied serialized models are not
accepted.

## Limitations

- New-spread physics fusion improves Brier score and calibration but not discrimination; F1 at
  0.5 is zero and ROC-AUC is below 0.5. `burning_now` logistic also has no thresholded positives.
- One labelled scenario cannot establish event-level generalization.
- The last checkpoint differs materially in fire extent; temporal extrapolation is difficult.
- The 0.5 threshold is reported consistently but is not optimized on the held-out checkpoint.
- Model artifacts are versioned as `blackout-logistic-v1`; metadata now includes a
  `selected_predictors` mapping alongside the fusion summary.
- The official portal schema is unavailable, so the blind CSV schema is explicitly provisional.
