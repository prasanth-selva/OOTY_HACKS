"""Firefighting unit state machines driven by the supplied resource table.

Capabilities are never hardcoded: unit count, start cells, speed, suppression capacity, and
cooldown are loaded from ``core_reference/resources.csv``. Each unit follows the state machine::

    available -> assigned -> traveling -> suppressing -> cooling_down -> available

A unit moves along an 8-connected least-cost path. It cannot move further than
``speed_m_per_min * 10`` metres per 10-minute step, cannot suppress more than its remaining
capacity, and cannot act while cooling down.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from fireline.intelligence.simulation import FireState
from fireline.intelligence.world import (
    CELL_COUNT,
    CELL_SIZE_M,
    DIAGONAL_M,
    GRID_SIZE,
    STEP_MINUTES,
    TerrainFields,
    cell_id,
    cell_index,
    neighbor_offsets,
)

AVAILABLE = "available"
ASSIGNED = "assigned"
TRAVELING = "traveling"
SUPPRESSING = "suppressing"
COOLING_DOWN = "cooling_down"
UNAVAILABLE = "unavailable"

DEFAULT_SUPPRESSION_LEVEL = 0.90
TREATMENT_RATE_PER_STEP = 3


class AgentError(ValueError):
    """Raised for invalid resource definitions or impossible unit actions."""


@dataclass(frozen=True)
class UnitSpec:
    unit_id: str
    start_cell: str
    start_index: int
    speed_m_per_min: float
    capacity_cells: int
    cooldown_min: int

    @property
    def step_budget_m(self) -> float:
        return self.speed_m_per_min * STEP_MINUTES

    @property
    def cooldown_steps(self) -> int:
        return int(math.ceil(self.cooldown_min / STEP_MINUTES))


def load_unit_specs(project_root: Path) -> list[UnitSpec]:
    """Load every unit and operational constraint from the supplied resources table."""
    path = (
        Path(project_root).resolve()
        / "datasets"
        / "processed"
        / "core_reference__resources.parquet"
    )
    if not path.is_file():
        raise FileNotFoundError("run `fireline prepare` first: resources table is missing")
    frame = pd.read_parquet(path)
    required = {"unit_id", "start_cell", "speed_m_per_min", "capacity_cells", "cooldown_min"}
    if not required.issubset(frame.columns):
        raise AgentError(f"resources table is missing {sorted(required - set(frame.columns))}")
    if frame.empty:
        raise AgentError("resources table contains no units")
    specs: list[UnitSpec] = []
    for row in frame.itertuples(index=False):
        speed = float(row.speed_m_per_min)
        capacity = int(row.capacity_cells)
        cooldown = int(row.cooldown_min)
        if speed <= 0 or capacity <= 0 or cooldown <= 0:
            raise AgentError(f"unit {row.unit_id} has non-positive operational limits")
        specs.append(
            UnitSpec(
                unit_id=str(row.unit_id),
                start_cell=str(row.start_cell),
                start_index=cell_index(str(row.start_cell)),
                speed_m_per_min=speed,
                capacity_cells=capacity,
                cooldown_min=cooldown,
            )
        )
    if len({spec.unit_id for spec in specs}) != len(specs):
        raise AgentError("duplicate unit identifiers in resources table")
    return specs


def step_distance_m(source: int, target: int) -> float:
    """Flat ground distance between two adjacent cells."""
    source_row, source_col = divmod(source, GRID_SIZE)
    target_row, target_col = divmod(target, GRID_SIZE)
    delta_row = abs(source_row - target_row)
    delta_col = abs(source_col - target_col)
    if max(delta_row, delta_col) != 1:
        raise AgentError(f"cells {source} and {target} are not adjacent")
    return DIAGONAL_M if delta_row and delta_col else CELL_SIZE_M


def find_path(
    fields: TerrainFields, start: int, goal: int, passable: np.ndarray | None = None
) -> list[int]:
    """A* over 8-connected cells with terrain-cost weighting. Returns cells excluding start."""
    if start == goal:
        return []
    if not 0 <= start < CELL_COUNT or not 0 <= goal < CELL_COUNT:
        raise AgentError("path endpoint is outside the grid")
    blocked = np.zeros(CELL_COUNT, dtype=bool) if passable is None else ~passable
    if blocked[goal]:
        return []
    offsets = neighbor_offsets()
    goal_row, goal_col = divmod(goal, GRID_SIZE)
    start_row, start_col = divmod(start, GRID_SIZE)
    # Admissible heuristic: straight-line distance divided by the fastest terrain factor.
    fastest = float(np.min(fields.travel_cost_factor))
    open_heap: list[tuple[float, float, int]] = [(0.0, 0.0, start)]
    came_from: dict[int, int] = {}
    cost_so_far: dict[int, float] = {start: 0.0}
    while open_heap:
        _, current_cost, current = heapq.heappop(open_heap)
        if current == goal:
            path: list[int] = []
            node = goal
            while node != start:
                path.append(node)
                node = came_from[node]
            return path[::-1]
        if current_cost > cost_so_far.get(current, float("inf")):
            continue
        row, col = divmod(current, GRID_SIZE)
        for delta_row, delta_col, distance in offsets:
            nxt_row, nxt_col = row + delta_row, col + delta_col
            if not (0 <= nxt_row < GRID_SIZE and 0 <= nxt_col < GRID_SIZE):
                continue
            nxt = nxt_row * GRID_SIZE + nxt_col
            if blocked[nxt]:
                continue
            new_cost = current_cost + distance * float(fields.travel_cost_factor[nxt])
            if new_cost < cost_so_far.get(nxt, float("inf")):
                cost_so_far[nxt] = new_cost
                came_from[nxt] = current
                heuristic = distance * 0.0
                straight = math.hypot(nxt_row - goal_row, nxt_col - goal_col) * 100.0
                heuristic = straight / max(fastest, 1e-6)
                heapq.heappush(open_heap, (new_cost + heuristic, new_cost, nxt))
    return []


def path_cost_m(fields: TerrainFields, start: int, goal: int) -> float:
    """Terrain-weighted movement cost in metres for travel-time estimates."""
    path = find_path(fields, start, goal)
    if not path:
        return 0.0 if start == goal else float("inf")
    total = 0.0
    previous = start
    for node in path:
        total += step_distance_m(previous, node) * float(fields.travel_cost_factor[node])
        previous = node
    return total


@dataclass
class UnitRuntime:
    spec: UnitSpec
    position: int
    status: str = AVAILABLE
    target: int | None = None
    assigned_cells: tuple[int, ...] = ()
    treated_in_assignment: set[int] = field(default_factory=set)
    path: list[int] = field(default_factory=list)
    remaining_capacity: int = 0
    cooldown_steps_left: int = 0
    travel_distance_m: float = 0.0
    treated_cells: int = 0
    busy_steps: int = 0
    explanation: str = "Awaiting tasking."
    last_assignment_step: int | None = None

    def __post_init__(self) -> None:
        if self.remaining_capacity == 0:
            self.remaining_capacity = self.spec.capacity_cells


class UnitManager:
    """Coordinates all firefighting units and enforces their operational constraints."""

    def __init__(self, specs: list[UnitSpec], suppression_level: float = DEFAULT_SUPPRESSION_LEVEL):
        if not specs:
            raise AgentError("at least one unit is required")
        self.specs = list(specs)
        self.suppression_level = float(suppression_level)
        self.units: list[UnitRuntime] = []
        self.step_index = 0
        self.total_steps = 0
        self.treated_log: list[dict[str, Any]] = []
        self.claimed_targets: dict[int, str] = {}
        self.violations: list[str] = []
        self.reassignments = 0
        self.reset()

    def reset(self) -> None:
        self.units = [UnitRuntime(spec=spec, position=spec.start_index) for spec in self.specs]
        self.step_index = 0
        self.total_steps = 0
        self.treated_log = []
        self.claimed_targets = {}
        self.violations = []
        self.reassignments = 0

    def available_units(self) -> list[UnitRuntime]:
        return [unit for unit in self.units if unit.status == AVAILABLE]

    def get(self, unit_id: str) -> UnitRuntime:
        for unit in self.units:
            if unit.spec.unit_id == unit_id:
                return unit
        raise AgentError(f"unknown unit {unit_id!r}")

    def apply_assignments(
        self,
        assignments: list[Any],
        fields: TerrainFields,
        step: int,
    ) -> None:
        """Apply planner assignments to currently available units only."""
        for assignment in assignments:
            unit = self.get(assignment.unit_id)
            if unit.status != AVAILABLE:
                continue
            target = int(assignment.target_index)
            if not 0 <= target < CELL_COUNT:
                self.violations.append(f"step {step}: unit {unit.spec.unit_id} target out of range")
                continue
            owner = self.claimed_targets.get(target)
            if owner is not None and owner != unit.spec.unit_id:
                continue
            cells = tuple(
                int(cell)
                for cell in getattr(assignment, "cells", (target,))
                if 0 <= int(cell) < CELL_COUNT and int(cell) != target
            )
            cells = (target, *dict.fromkeys(cells))
            if steps := find_path(fields, unit.position, target):
                route = steps
            else:
                route = []
            unit.target = target
            unit.assigned_cells = cells
            unit.treated_in_assignment = set()
            unit.path = route
            unit.last_assignment_step = step
            unit.explanation = str(getattr(assignment, "explanation", "Assigned by planner."))
            unit.status = SUPPRESSING if unit.position == target else ASSIGNED
            if unit.status == ASSIGNED:
                unit.status = TRAVELING
            self.claimed_targets[target] = unit.spec.unit_id
            self.reassignments += 1

    def _release(self, unit: UnitRuntime) -> None:
        if unit.target is not None and self.claimed_targets.get(unit.target) == unit.spec.unit_id:
            del self.claimed_targets[unit.target]
        unit.target = None
        unit.assigned_cells = ()
        unit.path = []
        unit.treated_in_assignment = set()

    def _begin_cooldown(self, unit: UnitRuntime) -> None:
        self._release(unit)
        unit.status = COOLING_DOWN
        unit.cooldown_steps_left = unit.spec.cooldown_steps
        unit.explanation = f"Capacity exhausted; cooling down for {unit.spec.cooldown_min} minutes."

    def _suppress_next(self, unit: UnitRuntime, state: FireState, step: int) -> bool:
        """Treat up to ``TREATMENT_RATE_PER_STEP`` cells in this sector.

        A unit treats at most its remaining capacity, never more than the per-step rate.
        """
        if unit.remaining_capacity <= 0:
            self._begin_cooldown(unit)
            return False
        pending = [cell for cell in unit.assigned_cells if cell not in unit.treated_in_assignment]
        if not pending:
            # Assignment sector is clear; remain available for the next tasking.
            self._release(unit)
            unit.status = AVAILABLE
            unit.explanation = "Sector treated; awaiting next tasking."
            return False
        acted = False
        for cell in pending[: min(TREATMENT_RATE_PER_STEP, unit.remaining_capacity)]:
            state.suppression[cell] = max(float(state.suppression[cell]), self.suppression_level)
            unit.treated_in_assignment.add(cell)
            unit.remaining_capacity -= 1
            unit.treated_cells += 1
            acted = True
            self.treated_log.append(
                {
                    "step": step,
                    "unit_id": unit.spec.unit_id,
                    "cell_index": cell,
                    "cell_id": cell_id(cell),
                }
            )
        last_cell = pending[0]
        if unit.remaining_capacity <= 0:
            self._begin_cooldown(unit)
        else:
            unit.explanation = (
                f"Suppressed {cell_id(last_cell)} with sector crew "
                f"({len(unit.assigned_cells) - len(unit.treated_in_assignment)} sector cells left, "
                f"capacity {unit.remaining_capacity})."
            )
        return acted

    def advance(self, fields: TerrainFields, state: FireState, step: int) -> None:
        """Advance every unit by one 10-minute step."""
        self.step_index = step
        self.total_steps = max(self.total_steps, step)
        for unit in self.units:
            if unit.status in (AVAILABLE, UNAVAILABLE):
                continue
            unit.busy_steps += 1
            if unit.status == COOLING_DOWN:
                unit.cooldown_steps_left = max(0, unit.cooldown_steps_left - 1)
                if unit.cooldown_steps_left == 0:
                    unit.status = AVAILABLE
                    unit.remaining_capacity = unit.spec.capacity_cells
                    unit.explanation = "Cooldown complete; ready for tasking."
                continue
            if unit.status == ASSIGNED:
                unit.status = TRAVELING
            if unit.status == TRAVELING:
                budget = unit.spec.step_budget_m
                while unit.path and budget > 0:
                    nxt = unit.path[0]
                    cost = step_distance_m(unit.position, nxt) * float(
                        fields.travel_cost_factor[nxt]
                    )
                    if cost > budget + 1e-9:
                        break
                    budget -= cost
                    unit.travel_distance_m += step_distance_m(unit.position, nxt)
                    unit.position = nxt
                    unit.path.pop(0)
                if not unit.path:
                    if unit.position == unit.target:
                        unit.status = SUPPRESSING
                        unit.explanation = "Arrived at target; beginning suppression."
                        self._suppress_next(unit, state, step)
                    else:
                        # No route exists; release the unit cleanly.
                        self.violations.append(
                            f"step {step}: unit {unit.spec.unit_id} has no route to target"
                        )
                        self._release(unit)
                        unit.status = AVAILABLE
                        unit.explanation = "No route to target; awaiting next tasking."
                continue
            if unit.status == SUPPRESSING:
                if unit.position != unit.target:
                    unit.status = TRAVELING
                    continue
                self._suppress_next(unit, state, step)

    def summaries(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for unit in self.units:
            row, col = divmod(unit.position, GRID_SIZE)
            target_position = None
            if unit.target is not None:
                target_row, target_col = divmod(unit.target, GRID_SIZE)
                target_position = {
                    "cell_id": cell_id(unit.target),
                    "x": target_col,
                    "y": target_row,
                }
            rows.append(
                {
                    "unit_id": unit.spec.unit_id,
                    "status": unit.status,
                    "cell_index": unit.position,
                    "cell_id": cell_id(unit.position),
                    "x": col,
                    "y": row,
                    "start_cell": unit.spec.start_cell,
                    "speed_m_per_min": unit.spec.speed_m_per_min,
                    "capacity_cells": unit.spec.capacity_cells,
                    "remaining_capacity": unit.remaining_capacity,
                    "cooldown_min": unit.spec.cooldown_min,
                    "cooldown_steps_left": unit.cooldown_steps_left,
                    "target": target_position,
                    "route": [cell_id(node) for node in unit.path],
                    "travel_distance_m": round(unit.travel_distance_m, 1),
                    "treated_cells": unit.treated_cells,
                    "explanation": unit.explanation,
                }
            )
        return rows

    def metrics(self) -> dict[str, Any]:
        total_distance = float(sum(unit.travel_distance_m for unit in self.units))
        total_treated = int(sum(unit.treated_cells for unit in self.units))
        capacity_total = sum(unit.spec.capacity_cells for unit in self.units)
        busy_steps = sum(unit.busy_steps for unit in self.units)
        unit_steps = len(self.units) * max(self.total_steps, 1)
        return {
            "unit_count": len(self.units),
            "resource_consumption_cells": total_treated,
            "travel_distance_m": round(total_distance, 1),
            "total_capacity_cells": int(capacity_total),
            "utilization_fraction": round(busy_steps / unit_steps, 4),
            "constraint_violations": len(self.violations),
            "reassignments": int(self.reassignments),
            "units": self.summaries(),
        }
