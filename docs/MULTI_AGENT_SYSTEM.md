# Multi-Agent Firefighting System

## Data-driven unit roster

Units and their constraints are loaded from the processed `core_reference__resources.parquet`
(source: `core_reference/resources.csv`). Nothing about unit count or capabilities is hardcoded;
`UnitManager` accepts any `UnitSpec` list, and a test verifies a custom two-unit roster works.

| Unit | Start cell | Speed (m/min) | Capacity (cells) | Cooldown (min) | Step budget (m / 10 min) | Cooldown (steps) |
|---|---|---:|---:|---:|---:|---:|
| U1 | C0000 | 90 | 8 | 30 | 900 | 3 |
| U2 | C0063 | 80 | 10 | 40 | 800 | 4 |
| U3 | C4032 | 70 | 12 | 45 | 700 | 5 |
| U4 | C4095 | 100 | 6 | 25 | 1000 | 3 |
| U5 | C0032 | 60 | 14 | 50 | 600 | 5 |
| U6 | C2048 | 85 | 9 | 35 | 850 | 4 |

Total deployment capacity is 59 cells. Cell coordinates are `row * 64 + column`; C0000 is the
north-west corner, C4095 the south-east corner.

## Unit state machine

```
AVAILABLE ──assign──► TRAVELING ──arrive──► SUPPRESSING ──capacity 0──► COOLING_DOWN
    ▲                     │                     │                            │
    └──── release ◄───────┴─── no route ────────┴──── cooldown reaches 0 ────┘
```

- **AVAILABLE:** ready for a new assignment.
- **TRAVELING:** following a planned A* path. Each step the unit advances along the path while
  the accumulated terrain-weighted path cost does not exceed its per-step budget
  (`speed_m_per_min × 10` metres).
- **SUPPRESSING:** at the anchor cell; each step it treats up to
  `TREATMENT_RATE_PER_STEP = 3` untreated cells from its assigned sector, limited by remaining
  capacity. At the end of the step, suppression values are written into the fire state and
  logged for coordination metrics.
- **COOLING_DOWN:** capacity exhausted. For `ceil(cooldown_min / 10)` steps the unit is
  unavailable and ignores new assignments. Its cooldown counter decrements each step; at zero it
  returns to AVAILABLE with capacity reset.

A unit with zero-length path (already at the target) enters SUPPRESSING immediately.

## Movement and pathfinding

- **A\*** over 8-connected cells (`agents.find_path`) with an admissible straight-line heuristic
  divided by the fastest terrain factor. Diagonal moves cost `√2 × 100 m × cost factor`, straight
  moves `100 m × cost factor`. The destination cell's travel-cost factor applies; it equals
  `1 + 0.025 * slope_deg + (2.5 if rock else 0)`, so rock cells are passable at a higher cost and
  no cell is removed from the grid.
- Returned paths exclude the start cell, which is asserted by tests along with adjacency between
  consecutive cells.
- **No teleporting:** tests check that every step's flat displacement is within the unit's step
  budget and that each cell on the planned path is adjacent to the previous one.
- If no path exists, the unit is released without moving.

## Sector assignment semantics

An `Assignment` contains `unit_id`, `target_index` (anchor), a tuple of `cells` (the sector),
a score, and an explanation. The sector is the anchor plus burnable cells inside a Chebyshev
radius-2 window with Manhattan distance ≤ 3 (up to 13 cells), ranked by planner value and limited
to the unit's remaining capacity at planning time. Assignments are ignored for units that are not
AVAILABLE or whose target was already claimed by an earlier assignment in the same batch.

Each treated cell receives `DEFAULT_SUPPRESSION_LEVEL` (0.9), which decays by 0.12 per step. A
cell with suppression at or above `extinguish_threshold = 0.55` is extinguished at the start of
the fire advance; otherwise suppression reduces ignition probability by
`1 - 0.90 * suppression`. Treating the same cell again in a later sortie is possible after
cooldown; `treated_log` keeps every event for audit.

## Constraint enforcement and audit

`UnitManager` records any violations it detects during assignment and advancement, and
`run_strategy` performs a final audit:

- remaining capacity must never be negative;
- cooldown counter must never be negative;
- every speed, capacity, and cooldown value must be positive;
- a unit cannot be assigned while travelling, suppressing, or cooling down;
- a unit is available at most once per planning step and targets are unique.

All benchmarked runs record **0 constraint violations**. Tests in `tests/intelligence/test_agents.py`
cover roster loading, non-hardcoded counts, per-step budgets, adjacency, capacity depletion,
cooldown timing, ignored assignments during cooldown, duplicate target rejection, and non-negative
capacity over a full multi-unit sortie.

## Interaction with simulation

The simulation step order for a step `s` is:

1. `UnitManager.apply_assignments` from the planner (if replanning is due),
2. `UnitManager.advance` — movement, suppression writing, cooldown transitions,
3. Fire simulator `advance` — ignition with updated suppression, active ageing, extinction.

The trace records per-step unit positions, statuses, remaining capacity, targets, treated counts,
and fire metrics, which the UI replays with a shared timeline.

## Known limits

- Units have no collision avoidance and may share cells while travelling.
- Assignment is re-planned every 3 steps or on weather change for the optimized strategy; units
  already suppressing continue until capacity is exhausted or a new plan is issued.
- Sector treatment prioritises cells by the planner value map, not by a learned treatment policy.
- The model is a synthetic benchmark abstraction; real firefighting logistics are out of scope.
