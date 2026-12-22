# Resource Optimisation and Strategy Benchmarking

## Phase 2 optimization experiments

Three bounded variants were evaluated under the identical five seeds, terrain, weather, resource
constraints, and 30-step horizon. None passed the multi-objective promotion gate:

| Variant | Damage reduction | Coordination efficiency | Decision |
|---|---:|---:|---|
| Existing planner | 3.47% | 0.214 | Retained |
| Perimeter-first | 3.14% | 0.309 | Reject: damage regression |
| Hybrid active/perimeter | 3.06% | 0.288 | Reject: damage regression |
| Capacity-aware sectors | 3.14% | 0.232 | Reject: damage regression |

All runs had zero operational constraint violations. The original planner remains deployed because
the supplied capacity is more effective extinguishing active spread sources, even though that
lowers the metric defined as treatments that remain unaffected. Evidence is retained in
`evaluation/strategy_benchmark_candidate_*.json` and the scientific experiment ledger.

## Strategies compared

All strategies run on the same initial state, weather series, physics calibration, and random
seeds (common random numbers). Only the tasking logic differs.

| Strategy | Tasking logic |
|---|---|
| `none` | No units are created or tasked; fire spreads freely. |
| `conventional` | Reactive baseline: repeatedly targets the highest-value **active** fire cell (active density and active mask) with the nearest available unit, claims a 3 × 3 window around it, and ignores forecast risk. |
| `optimized` | Adaptive receding-horizon planner: scores candidate cells from forecast risk and active fire, weights by uncertainty, solves a bounded assignment problem, and replans every 3 steps or when the weather changes. |

## Optimized planner

At each planning step (`optimization.StrategyPlanner.plan`):

1. **Risk and uncertainty.** `benchmark.make_risk_provider` runs a 6-member seeded physics
   forecast from the current state over 6 steps and uses `new_60m` risk; uncertainty is
   `2 * sqrt(risk * (1 - risk))` clipped to `[0, 1]`. The provider caches its result for 3 steps,
   or refreshes earlier when wind direction shifts by more than 30° or wind speed by more than
   3 m/s. The planner is called every simulation step.
2. **Value map.** For unaffected burnable cells, `value = risk * (1 + neighbour_risk)`. For active
   cells, `value = 0.30 + 0.70 * clip(2 * neighbour_risk, 0, 1)`. The combined value is
   multiplied by `(1 + 0.25 * uncertainty)`, so uncertain candidate cells receive an exploration
   bonus. If no forecast provider is supplied, a deterministic local fallback risk is derived from
   active-cell density.
3. **Candidate generation.** Candidate anchors are selected in descending value order without
   Chebyshev-adjacent overlap, up to `min(60, max(12, 10 * available_units))` cells; low-value
   candidates below 15% of the top value are dropped.
4. **Cost matrix.** For each available unit and candidate anchor, costs combine terrain-weighted
   travel from a Dijkstra cost map (`travel_cost_map`) with lost opportunity value. Units with no
   route get a prohibitive cost.
5. **Assignment solve.** `solve_assignment` uses SciPy `linear_sum_assignment` when the matrix is
   finite. If the solve takes longer than `solver_budget_seconds = 0.25` or raises, a stable
   greedy fallback assigns lowest-cost unused (unit, candidate) pairs. `SolverReport` records
   solver name, elapsed time, assigned count, and fallback use.
6. **Sector construction.** The anchor plus burnable cells within Chebyshev radius 2 and Manhattan
   distance ≤ 3 are ranked by value and clipped to the unit's remaining capacity.
7. **Execution.** Units move via A*, treat up to 3 cells per step, and cool down per the supplied
   constraints (see `docs/MULTI_AGENT_SYSTEM.md`).

## Unit tests for the planner

`tests/intelligence/test_optimization.py` covers:

- optimal 3×3 Hungarian solution, unique rows/columns in greedy fallback, non-finite matrix
  fallback, empty matrix handling, invalid shape rejection;
- terrain cost map symmetry of scaling (doubling all cost factors doubles all costs);
- planner sector/capacity bounds and uniqueness;
- optimized planner selects a strong risk hotspot while conventional tasking ignores the risk
  hotspot and acts on active fire;
- unknown strategy rejection;
- deterministic single-strategy run (identical metrics across repeated runs);
- multi-strategy benchmark structure and zero constraint violations.

## Benchmark protocol

- Scenario/checkpoint: CAL01 at checkpoint 42 (7 h), horizon 30 steps (5 h).
- Seeds: 2026–2030 (5 seeds, shared across strategies).
- Weather: nominal reference series; wind-shift perturbation changes to 270° at 12 m/s at step 12.
- Each run uses the default calibrated physics config (`burn_duration_steps=6`, `spread_bias=0`).
- Metrics aggregated across seeds as mean and population standard deviation.

### Metric definitions

- **final_affected:** affected cells at the horizon (active + burned).
- **newly_affected:** cells affected after the cutoff that were not affected at the cutoff.
- **burned-area reduction %:** `(mean_none - mean_strategy) / mean_none × 100`.
- **protected_area_gain_cells:** difference in mean protected burnable cells versus no intervention.
- **burned_area_change_pct / reduction_pct:** signed changes relative to none.
- **protected_burnable_cells:** burnable cells unaffected at cutoff and still unaffected at horizon.
- **peak_active:** maximum simultaneous active cells over the run.
- **containment_step:** first step after which the fire stays contained; `None` if never reached.
- **resource_consumption_cells:** total cells treated across all units and sorties.
- **travel_distance_m:** total unit travel distance in metres.
- **coordination_efficiency:** fraction of treated cell events that remain unaffected at the horizon.
- **utilization_fraction:** total treated cells divided by total deployment capacity over sorties.
- **constraint_violations:** count of detected movement/capacity/cooldown/assignment violations.

## Measured benchmark results

Run: `fireline benchmark --all --seeds 5` → `outputs/benchmarks/` and
`evaluation/strategy_benchmark_{nominal,wind_shift}.json`.

### Nominal weather

| Strategy | Final affected | Reduction | Newly affected | Protected burnable | Resource cells | Travel | Coord. eff. | Violations |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| none | 2971.4 ± 52.1 | — | 1760.4 | 918.6 | 0 | 0 | 0.00 | 0 |
| conventional | 2968.2 ± 53.8 | 0.11% | 1757.2 | 921.8 | 137.8 | 53.9 km | 0.00 | 0 |
| optimized | 2868.4 ± 57.7 | **3.47%** | 1657.4 | 1021.6 | 202.0 | 28.2 km | 0.21 | 0 |

Paired per-seed final-affected differences (optimized − none): −126, −125, −92, −102, −70 cells.
Conventional − none: −3, −1, −7, 0, −5. Optimized gain: 103.0 protected cells.

### Wind-shift perturbation (step 12 → 270°, 12 m/s)

| Strategy | Final affected | Reduction | Newly affected | Protected burnable | Resource cells | Travel | Coord. eff. | Violations |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| none | 3377.8 ± 40.9 | — | 2166.8 | 512.2 | 0 | 0 | 0.00 | 0 |
| conventional | 3377.2 ± 41.5 | 0.02% | 2166.2 | 512.8 | 138.4 | 54.4 km | 0.00 | 0 |
| optimized | 3268.4 ± 55.9 | **3.24%** | 2057.4 | 621.6 | 192.2 | 31.5 km | 0.16 | 0 |

Paired differences (optimized − none): −179, −99, −90, −88, −91 cells. Gain: 109.4 protected cells.

### Interpretation (honest)

- The optimized planner reduces affected area by about 3.2–3.5% relative to no intervention and
  beats the conventional baseline, consistently across seeds and under a wind perturbation.
- The absolute effect is small because total treatment capacity (59 cells per deployment) is tiny
  compared with fire size (~3,000 cells at horizon); containment is never reached within 30 steps.
- The planner travels less than the conventional baseline (28.2 km vs 53.9 km) because risk
  prioritisation avoids repeated long trips to already-burned areas.
- Resource consumption is higher for optimized (202 vs 138 cells), which is expected: better
  tasking keeps units productive instead of idling after targets burn over.
- Coordination efficiency is low (0.21 nominal, 0.16 wind-shift): most treated cells are later
  reached by fire. This is measured and reported, not hidden.
- The optimized strategy is a bounded heuristic with a greedy fallback, not a proven global
  optimum. The solver time-budget check occurs after the Hungarian solve, so fallback is triggered
  when the solve is slow or fails, not by pre-emptive timeout.

Machine-readable outputs: `evaluation/strategy_benchmark_nominal.json`,
`evaluation/strategy_benchmark_wind_shift.json`, `outputs/benchmarks/benchmark_*_runs.csv`.
