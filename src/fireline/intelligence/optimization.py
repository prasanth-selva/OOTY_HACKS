"""Containment planners: no action, conventional greedy, and adaptive optimisation.

All planners only task currently available units. Assignment is bounded: a Hungarian
(linear-sum) solve with a hard time budget and a deterministic greedy fallback. The optimised
planner is a bounded receding-horizon heuristic over forecast risk; it is not claimed to be
globally optimal.
"""

from __future__ import annotations

import heapq
import math
import time
from dataclasses import dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment

from fireline.intelligence.agents import UnitManager, UnitRuntime
from fireline.intelligence.simulation import ACTIVE, UNAFFECTED, FireState
from fireline.intelligence.world import (
    CELL_COUNT,
    GRID_SIZE,
    TerrainFields,
    WeatherStep,
    neighbor_offsets,
)

STRATEGIES = ("none", "conventional", "optimized")


class OptimizationError(ValueError):
    """Raised for unknown strategies or invalid assignment inputs."""


@dataclass(frozen=True)
class Assignment:
    unit_id: str
    target_index: int
    cells: tuple[int, ...]
    score: float
    explanation: str


@dataclass
class SolverReport:
    solver: str
    elapsed_seconds: float
    assigned: int
    fallback_used: bool
    budget_seconds: float


def travel_cost_map(fields: TerrainFields, source: int) -> np.ndarray:
    """Dijkstra terrain-weighted travel cost in metres from one source cell to all cells."""
    distance = np.full(CELL_COUNT, np.inf, dtype=float)
    distance[source] = 0.0
    heap: list[tuple[float, int]] = [(0.0, source)]
    offsets = neighbor_offsets()
    while heap:
        cost, node = heapq.heappop(heap)
        if cost > distance[node]:
            continue
        row, col = divmod(node, GRID_SIZE)
        for delta_row, delta_col, step_m in offsets:
            nxt_row, nxt_col = row + delta_row, col + delta_col
            if not (0 <= nxt_row < GRID_SIZE and 0 <= nxt_col < GRID_SIZE):
                continue
            nxt = nxt_row * GRID_SIZE + nxt_col
            candidate = cost + step_m * float(fields.travel_cost_factor[nxt])
            if candidate < distance[nxt]:
                distance[nxt] = candidate
                heapq.heappush(heap, (candidate, nxt))
    return distance


def _neighbor_sum(values: np.ndarray) -> np.ndarray:
    """Sum of eight-neighbour values for every cell (zero outside the grid)."""
    grid = values.reshape(GRID_SIZE, GRID_SIZE)
    padded = np.pad(grid, 1, mode="constant", constant_values=0.0)
    total = np.zeros_like(grid, dtype=float)
    for delta_row in (-1, 0, 1):
        for delta_col in (-1, 0, 1):
            if delta_row == 0 and delta_col == 0:
                continue
            total += padded[
                1 + delta_row : 1 + delta_row + GRID_SIZE,
                1 + delta_col : 1 + delta_col + GRID_SIZE,
            ]
    return total.ravel()


def solve_assignment(
    cost_matrix: np.ndarray,
    budget_seconds: float = 0.25,
    force_greedy: bool = False,
) -> tuple[list[tuple[int, int]], SolverReport]:
    """Minimum-cost rectangular assignment with a bounded greedy fallback."""
    begin = time.perf_counter()
    matrix = np.asarray(cost_matrix, dtype=float)
    if matrix.ndim != 2:
        raise OptimizationError("cost matrix must be two-dimensional")
    rows, cols = matrix.shape
    if rows == 0 or cols == 0:
        return [], SolverReport("trivial", time.perf_counter() - begin, 0, False, budget_seconds)
    pairs: list[tuple[int, int]] = []
    solver = "hungarian"
    fallback = False
    if not force_greedy and np.isfinite(matrix).all():
        try:
            row_index, col_index = linear_sum_assignment(matrix)
            elapsed = time.perf_counter() - begin
            if elapsed <= budget_seconds:
                pairs = [(int(r), int(c)) for r, c in zip(row_index, col_index, strict=True)]
            else:
                fallback = True
        except (ValueError, MemoryError):
            fallback = True
    else:
        fallback = True
    if fallback or not np.isfinite(matrix).all():
        solver = "greedy_fallback"
        fallback = True
        safe = np.where(np.isfinite(matrix), matrix, 1e9)
        order = np.argsort(safe, axis=None, kind="stable")
        used_rows: set[int] = set()
        used_cols: set[int] = set()
        pairs = []
        for flat in order:
            row = int(flat // cols)
            col = int(flat % cols)
            if row in used_rows or col in used_cols:
                continue
            used_rows.add(row)
            used_cols.add(col)
            pairs.append((row, col))
            if len(used_rows) == rows or len(used_cols) == cols:
                break
    pairs.sort(key=lambda item: item[0])
    return pairs, SolverReport(
        solver=solver,
        elapsed_seconds=time.perf_counter() - begin,
        assigned=len(pairs),
        fallback_used=fallback,
        budget_seconds=budget_seconds,
    )


def _sector_cells(
    fields: TerrainFields,
    state: FireState,
    anchor: int,
    value: np.ndarray,
    limit: int,
) -> tuple[int, ...]:
    """Anchor plus nearby cells, highest value first, constrained to unit capacity."""
    if limit <= 0:
        return ()
    anchor_row, anchor_col = divmod(anchor, GRID_SIZE)
    cells = [anchor]
    neighbors: list[tuple[float, int]] = []
    for delta_row in (-2, -1, 0, 1, 2):
        for delta_col in (-2, -1, 0, 1, 2):
            if delta_row == 0 and delta_col == 0:
                continue
            if abs(delta_row) + abs(delta_col) > 3:
                continue
            row, col = anchor_row + delta_row, anchor_col + delta_col
            if not (0 <= row < GRID_SIZE and 0 <= col < GRID_SIZE):
                continue
            index = row * GRID_SIZE + col
            if not fields.burnable[index]:
                continue
            neighbors.append((float(value[index]), index))
    neighbors.sort(key=lambda item: (-item[0], item[1]))
    for _, index in neighbors:
        if index not in cells:
            cells.append(index)
        if len(cells) >= limit:
            break
    return tuple(cells[:limit])


class StrategyPlanner:
    """Task units according to the selected intervention strategy."""

    def __init__(
        self,
        strategy: str,
        fields: TerrainFields,
        replan_interval: int = 3,
        solver_budget_seconds: float = 0.25,
        uncertainty_weight: float = 0.25,
    ) -> None:
        if strategy not in STRATEGIES:
            raise OptimizationError(f"unknown strategy {strategy!r}")
        self.strategy = strategy
        self.fields = fields
        self.replan_interval = max(1, int(replan_interval))
        self.solver_budget_seconds = float(solver_budget_seconds)
        self.uncertainty_weight = float(uncertainty_weight)
        self.last_report: SolverReport | None = None
        self.explanations: list[str] = []

    def _cost_matrix(
        self,
        units: list[UnitRuntime],
        candidates: np.ndarray,
        value: np.ndarray,
    ) -> np.ndarray:
        matrix = np.empty((len(units), len(candidates)), dtype=float)
        normalized = value[candidates]
        peak = float(normalized.max()) if normalized.size else 0.0
        normalized = normalized / peak if peak > 0 else np.zeros_like(normalized)
        for row, unit in enumerate(units):
            costs = travel_cost_map(self.fields, unit.position)
            budget = unit.spec.step_budget_m
            for col, cell in enumerate(candidates):
                travel_steps = float(costs[cell]) / max(budget, 1e-6)
                if not math.isfinite(travel_steps):
                    travel_steps = 1e6
                ratio = unit.remaining_capacity / max(unit.spec.capacity_cells, 1)
                matrix[row, col] = (
                    travel_steps + 6.0 * (1.0 - float(normalized[col])) + 0.25 * (1.0 - ratio)
                )
        return matrix

    def _candidates(
        self,
        state: FireState,
        value: np.ndarray,
        maximum: int,
    ) -> np.ndarray:
        eligible = self.fields.burnable & ((state.status == UNAFFECTED) | (state.status == ACTIVE))
        indices = np.flatnonzero(eligible)
        if indices.size == 0:
            return indices
        order = indices[np.lexsort((indices, -value[indices]))]
        selected: list[int] = []
        for index in order:
            row, col = divmod(int(index), GRID_SIZE)
            conflict = False
            for chosen in selected:
                chosen_row, chosen_col = divmod(chosen, GRID_SIZE)
                if max(abs(row - chosen_row), abs(col - chosen_col)) <= 1:
                    conflict = True
                    break
            if conflict:
                continue
            selected.append(int(index))
            if len(selected) >= maximum:
                break
        return np.array(selected, dtype=int)

    def _assign(
        self,
        units: list[UnitRuntime],
        candidates: np.ndarray,
        value: np.ndarray,
        state: FireState,
        explanation: str,
        force_single_unit: bool = False,
    ) -> list[Assignment]:
        if not units or candidates.size == 0:
            self.last_report = SolverReport("idle", 0.0, 0, False, self.solver_budget_seconds)
            return []
        if force_single_unit:
            # Conventional greedy path: nearest available unit to the single top candidate.
            matrix = self._cost_matrix(units, candidates[:1], value)
            row = int(np.argmin(matrix[:, 0]))
            pairs = [(row, 0)]
            report = SolverReport("greedy", 0.0, 1, False, self.solver_budget_seconds)
            self.last_report = report
        else:
            matrix = self._cost_matrix(units, candidates, value)
            pairs, report = solve_assignment(matrix, self.solver_budget_seconds)
            self.last_report = report
        assignments: list[Assignment] = []
        for row, col in pairs:
            unit = units[row]
            anchor = int(candidates[col])
            cells = _sector_cells(
                self.fields, state, anchor, value, min(unit.remaining_capacity, 25)
            )
            assignments.append(
                Assignment(
                    unit_id=unit.spec.unit_id,
                    target_index=anchor,
                    cells=cells,
                    score=float(value[anchor]),
                    explanation=explanation,
                )
            )
        return assignments

    def plan(
        self,
        step: int,
        state: FireState,
        weather: WeatherStep,
        unit_manager: UnitManager,
        risk_map: np.ndarray | None = None,
        uncertainty: np.ndarray | None = None,
    ) -> list[Assignment]:
        del weather
        if self.strategy == "none":
            self.last_report = SolverReport("none", 0.0, 0, False, self.solver_budget_seconds)
            return []
        available = unit_manager.available_units()
        if not available:
            self.last_report = SolverReport("busy", 0.0, 0, False, self.solver_budget_seconds)
            return []

        active = state.active
        active_density = _neighbor_sum(active.astype(float))

        if self.strategy == "conventional":
            # React only to current fire: active cells and their immediate unburned neighbours.
            value = np.where(
                self.fields.burnable & ((state.status == UNAFFECTED) | (state.status == ACTIVE)),
                0.35 * active_density
                + 0.75 * active.astype(float)
                + 1e-4 * (CELL_COUNT - np.arange(CELL_COUNT)) / CELL_COUNT,
                0.0,
            )
            assignments: list[Assignment] = []
            remaining_units = list(available)
            claimed_mask = np.zeros(CELL_COUNT, dtype=bool)
            for _ in remaining_units:
                masked_value = np.where(claimed_mask, 0.0, value)
                candidates = self._candidates(state, masked_value, 1)
                if candidates.size == 0 or float(masked_value[candidates[0]]) <= 0.0:
                    break
                pair_units = list(remaining_units)
                single = self._assign(
                    pair_units,
                    candidates,
                    masked_value,
                    state,
                    "Conventional: nearest unit to the most intense current fire cell.",
                    force_single_unit=True,
                )
                if not single:
                    break
                assignment = single[0]
                assignments.append(assignment)
                remaining_units = [
                    unit for unit in remaining_units if unit.spec.unit_id != assignment.unit_id
                ]
                anchor_row, anchor_col = divmod(assignment.target_index, GRID_SIZE)
                for delta_row in (-1, 0, 1):
                    for delta_col in (-1, 0, 1):
                        row, col = anchor_row + delta_row, anchor_col + delta_col
                        if 0 <= row < GRID_SIZE and 0 <= col < GRID_SIZE:
                            claimed_mask[row * GRID_SIZE + col] = True
            return assignments

        # Optimised: forecast-risk frontier plus active spread sources, uncertainty-weighted.
        if risk_map is None:
            risk = 0.25 * _neighbor_sum(active.astype(float)) / 8.0
            risk = np.where(active, 0.35, risk)
        else:
            risk = np.clip(np.asarray(risk_map, dtype=float), 0.0, 1.0)
        if uncertainty is None:
            uncertainty_map = np.zeros(CELL_COUNT, dtype=float)
        else:
            uncertainty_map = np.clip(np.asarray(uncertainty, dtype=float), 0.0, 1.0)
        neighbor_risk = _neighbor_sum(risk) / 8.0
        source_value = np.where(active, 0.30 + 0.70 * np.clip(neighbor_risk * 2.0, 0.0, 1.0), 0.0)
        protected_value = np.where(
            self.fields.burnable & (state.status == UNAFFECTED), risk * (1.0 + neighbor_risk), 0.0
        )
        value = np.maximum(protected_value, source_value) * (
            1.0 + self.uncertainty_weight * uncertainty_map
        )
        value = np.where(self.fields.burnable, value, 0.0)
        maximum = min(60, max(12, 10 * len(available)))
        candidates = self._candidates(state, value, maximum)
        if candidates.size > 0:
            top_value = float(value[candidates[0]])
            candidates = candidates[value[candidates] >= 0.15 * top_value]
        self.explanations = [
            f"Receding-horizon risk planning at step {step}: "
            f"{len(candidates)} candidate sectors, {len(available)} units available."
        ]
        return self._assign(
            available,
            candidates,
            value,
            state,
            "Optimised: forecast-risk sector with lowest travel and capacity cost.",
        )
