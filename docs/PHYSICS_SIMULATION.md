# Physics Simulation

## Grid and state

- 64 × 64 cells, 100 m cell size, 10-minute steps, 4,096 cells (`row * 64 + column`).
- Each cell has one state: `0` unaffected, `1` active, `2` burned, `3` unburnable (rock).
- `affected` is the union of active and burned cells. Only burnable cells can ignite.
- State also tracks `active_age` (steps spent actively burning), `suppression` in `[0, 1]`, and
  the `affected` mask. Rock cells (206 of 4,096) never ignite or carry fuel.

## Terrain and weather inputs

`world.py` derives static fields from processed terrain and transitions tables:

- elevation (metres, cleaned, missing filled with the median), and terrain slope in degrees computed
  from elevation gradients at 100 m spacing (`np.gradient`),
- fuel density and fuel moisture (cleaned, with documented fallbacks where original values are
  missing: `DEFAULT_FUEL_DENSITY` / `DEFAULT_FUEL_MOISTURE` in `world.py`),
- land-cover factor: forest 1.00, shrub 0.92, grass 1.12, rock 0.00,
- terrain travel-cost factor: `1 + 0.025 * slope_deg + (2.5 if rock else 0)`, used by unit movement
  and routing (rock is passable at a higher cost).

Weather series come from two sources: hourly reference stations (`reference_weather_series`) for
CAL01 development, or scenario packets (`packet_weather_series`, persistence from packets available
at the cutoff) for blind/blackout experiments. Each `WeatherStep` holds wind speed, wind-from
direction in degrees, temperature, and relative humidity. Wind is converted to the unit vector the
wind blows **toward**, so downwind neighbours have a positive projection. Optional wind-shift
perturbations replace wind direction and speed from a chosen offset onward.

## Ignition kernel

For each burning cell (`src`) and each 8-connected neighbour (`tgt`), the directional ignition
probability per step is:

```
logit(p) = -1.1863
         + spread_bias
         + 3.0655 * fuel_density[tgt]
         - 4.9203 * fuel_moisture[tgt]
         + 0.0452 * directional_slope_deg
         + 0.1215 * wind_toward_speed_ms
         - 0.0088 * distance_m

q = p * environment_factor * land_cover_factor[tgt]
target ignition probability = 1 - Π_sources (1 - q_source)
effective probability = target_probability * (1 - 0.90 * suppression[tgt])
```

- Coefficients are fitted by logistic regression from the supplied
  `core_reference/historical_transitions.csv` transitions (12,000 training rows, training Brier
  0.1163).
- `wind_toward_speed_ms` is the wind vector projected onto the unit direction from source to
  target, so downwind spread is favoured and upwind spread is suppressed. Calm wind makes all
  directions equal.
- `directional_slope_deg = degrees(atan2((elevation[tgt] - elevation[src]) / distance_m, 1))`:
  upslope spread is favoured, downslope is suppressed.
- `environment_factor = 1 + environment_weight * (humidity_factor * temperature_factor - 1)` where
  humidity factor is `clip(1.18 - 0.55 * RH, 0.55, 1.35)` and temperature factor is
  `clip(0.82 + 0.012 * (T - 20), 0.6, 1.35)`.
- The combined probability is clipped to `[0, 1]`; rock cells and already-active cells cannot
  ignite. Multiple burning neighbours combine multiplicatively through survival.

Calibration settings (`SimConfig` defaults): `burn_duration_steps=6`, `spread_bias=0.0`,
`suppression_decay=0.12`, `suppression_strength=0.90`, `extinguish_threshold=0.55`,
`environment_weight=1.0`, `seed=2026`. An active cell increments its age, burns for up to 6 steps
and expires to `BURNED` when `active_age > 6`; burned cells cannot re-ignite. At the start of
each step, any active cell with `suppression >= 0.55` is extinguished to `BURNED`. Suppression
decays by 0.12 per step toward zero. Each member draws ignition from a seeded NumPy generator,
which makes runs exactly reproducible for a given config and seed.

### Calibration evidence

- Default configuration on CAL01 checkpoint 42 → 12 steps tracks checkpoint-54 observed growth
  within ~5% in development runs; the unit test `test_default_physics_calibration_tracks_cal01_growth`
  asserts a 15% tolerance with seed 2026 (measured test run: passes).
- Holdout 54 → 66 in the validation protocol differs from the observed final affected count by
  about 4.7% (development measurement; fixed seed, default calibration).
- These are synthetic benchmark checks, not field validation.

## Monte Carlo forecast

`FireSimulator.forecast_probabilities(active_probability, affected_probability, weather_series,
members, seed, horizon_steps, suppression)` runs `members` seeded member simulations from the
probability-thresholded reconstructed state and returns per-cell probabilities:

- `active_now`, `affected_now`: probability a cell is active / affected at the next checkpoint,
- `new_30m`, `new_60m`: probability a cell is currently unaffected and becomes affected within
  3 or 6 steps (30 or 60 minutes).

With 24 members, seed 777, horizon 6, the forecast supports the fusion layer. All outputs are
bounded in `[0, 1]` and satisfy the logical invariants enforced in `project_probabilities`:
active ≤ affected, new_30m ≤ new_60m, new_60m ≤ 1 − affected.

These Monte Carlo probabilities are **uncalibrated raw physics frequencies**; `forecast.py` fits a
two-parameter logistic recalibrator on logit(physics probability) using CAL01 data only:

- calibrator selection cutoffs: 18, 30, 42; weight selection on checkpoint 54;
- calibrator refit on 18, 30, 42, 54; final holdout check on checkpoint 66 (never used to fit);
- fusion weights are selected from a fixed grid on validation checkpoint 54 and are `1.0` for both
  `new_30m` and `new_60m` (pure calibrated physics), recorded in `models/physics_fusion.json`.

### Validation caveat

Physics forecasts are generated from the reconstructed state at cutoff `T` and propagated forward
under reference weather; members=24 and seed=777 for artifact generation, while the live benchmark
risk provider uses 6 members with per-step seeds. See `docs/ML_METHODOLOGY.md` and
`docs/LIMITATIONS.md` for the measured discrimination caveat (ROC-AUC below 0.5 on new-spread
targets).

## Determinism and invariants

Tested properties (`tests/intelligence/test_simulation.py`):

- Same config and seed ⇒ identical trace and final counts; different seed ⇒ different outcome.
- Grid-boundary safety (corner ignition), cumulative affected never decreases, burned cells never
  re-ignite, rock cells never enter `affected`, and affected = active + burned.
- Directional wind shifts the spread centroid east or west as expected.
- Suppression ring blocks spread and extinguishes active cells.
- Forecast outputs are bounded, logically constrained, deterministic, and zero when the state has
  no active fire.
- Invalid inputs (empty weather, non-positive horizon, zero burn duration) raise `SimulationError`.

## Performance

Vectorised NumPy neighbour probability computation; a 30-step, 6-unit optimized run takes roughly
1–2 seconds on a CPU. The backend runs jobs in a small thread pool to keep the UI responsive.
