# BLACKOUT Intelligence

## Arrival-time processing

For checkpoint `T`, FIRELINE selects packets from the requested scenario only when both
`available_step <= T` and `event_step <= T`. The second condition is defensive against malformed
packets; the official preprocessor already rejects event-before-arrival inconsistencies. All
reliability, age, agreement, peak, weather and neighbor statistics are calculated after this gate.

## Reconstruction

For each of 4,096 cells, the reconstruction reports active and cumulative affected priors,
observation confidence, uncertainty, sensor coverage, source count, conflicts and observation age.
Reliability combines quality hints with age and cross-source agreement. A lone source is capped and
is not treated as self-confirming. Rock cells are excluded before spatial neighbor propagation.
Weather components are plausibility-masked independently, and circular wind is averaged in vector
space.

## Forecast targets and export

`fireline infer` generates exactly 40,960 rows: two blind scenarios, five checkpoints, and 4,096
cells. The provisional columns are:

- `scenario_id`, `cutoff_step`, `cell_id`
- `probability_active_burning`
- `probability_cumulative_affected`
- `probability_new_affected_30m`
- `probability_new_affected_60m`

Before writing, probabilities are projected and validated so active never exceeds cumulative,
30-minute spread never exceeds 60-minute spread, and new spread never exceeds the probability of
being currently unaffected. Duplicate keys, missing/non-finite values, incomplete coverage and
out-of-range probabilities fail the export.

Before export, `predict_checkpoint` replaces `new_affected_30m` and `new_affected_60m` with the
validated physics-fusion probabilities (fusion weight 1.0) and keeps logistic predictions for
active burning and cumulative affected. Holdout metrics and their limitations are in
`docs/ML_METHODOLOGY.md`.

The schema adapter must be updated when the competition portal publishes its final specification.

## Sensor health

`sensor_health.py` computes, for a scenario and checkpoint:

- per-source packets available, cells covered, delayed packets, mean/max delay, mean age, quality
  hint, agreement, reliability, and share of packets (sorted by mean reliability);
- overall observed cells, blackout cells (4,096 − observed), conflict cells (thermal spread above
  2 × agreement scale), stale cells, delayed count, median/max delay, mean quality and reliability;
- weather station count, delayed weather packets, max delay, and missing component counts.

Reliability combines quality hint × agreement × diversity (lone-source cap) × age decay, clipped
to [0, 1]. With no valid packets, the overall counts are zero and blackout = 4,096; the system
reports the gap rather than fabricating observations. Tests cover delayed/conflicting/stale
packets, total blackout, and consistency with the official CAL01 data.

## Blind isolation

- `BLIND01` and `BLIND02` have no truth rows; only observations exist.
- The export contains 2 × 5 × 4,096 = 40,960 rows; the validator rejects duplicates, missing keys,
  non-finite values, out-of-bounds probabilities, and logical violations.
- A SHA-256 sidecar (`outputs/blind_predictions_provisional.csv.sha256`) records determinism;
  offline inference inside a no-network namespace reproduces the same hash.
- Tests in `tests/intelligence/test_forecast.py` append future thermal and weather packets with
  `available_step = T + 1` and assert that the checkpoint-18 blind forecast DataFrame is identical.
