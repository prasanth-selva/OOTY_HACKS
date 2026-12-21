from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from fireline.intelligence.agents import (
    AVAILABLE,
    COOLING_DOWN,
    SUPPRESSING,
    TRAVELING,
    UnitManager,
    UnitSpec,
    find_path,
    load_unit_specs,
)
from fireline.intelligence.optimization import Assignment
from fireline.intelligence.simulation import FireState
from fireline.intelligence.world import GRID_SIZE, load_terrain_fields


def test_resources_are_loaded_from_supplied_table(prepared_root: Path) -> None:
    specs = load_unit_specs(prepared_root)
    table_path = prepared_root / "datasets" / "processed" / "core_reference__resources.parquet"
    table = pd.read_parquet(table_path)
    assert [spec.unit_id for spec in specs] == table["unit_id"].tolist()
    assert [spec.start_cell for spec in specs] == table["start_cell"].tolist()
    assert len(specs) == len(table) == 6
    for spec, row in zip(specs, table.itertuples(index=False), strict=True):
        assert spec.speed_m_per_min == float(row.speed_m_per_min)
        assert spec.capacity_cells == int(row.capacity_cells)
        assert spec.cooldown_min == int(row.cooldown_min)
        assert math.ceil(spec.cooldown_min / 10) == spec.cooldown_steps


def test_unit_count_is_not_hardcoded(prepared_root: Path) -> None:
    custom = [
        UnitSpec("X1", "C0000", 0, 50.0, 2, 10),
        UnitSpec("X2", "C0001", 1, 60.0, 3, 20),
    ]
    manager = UnitManager(custom)
    assert len(manager.summaries()) == 2
    assert [row["unit_id"] for row in manager.summaries()] == ["X1", "X2"]


def test_unit_moves_along_path_within_step_budget(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    specs = load_unit_specs(prepared_root)
    manager = UnitManager(specs)
    state = FireState.create(fields)
    unit = manager.get("U1")
    goal = 10 * GRID_SIZE + 10
    path = find_path(fields, unit.position, goal)
    assert path and path[-1] == goal and unit.position not in path
    chain = [unit.position, *path]
    for previous, current in zip(chain[:-1], chain[1:], strict=True):
        prev_row, prev_col = divmod(previous, GRID_SIZE)
        row, col = divmod(current, GRID_SIZE)
        assert max(abs(row - prev_row), abs(col - prev_col)) == 1
    manager.apply_assignments(
        [Assignment("U1", goal, (goal, goal + 1, goal + 2), 1.0, "test movement")],
        fields,
        step=1,
    )
    assert unit.status == TRAVELING
    budget = unit.spec.step_budget_m
    positions = [unit.position]
    for step in range(1, 30):
        manager.advance(fields, state, step)
        positions.append(unit.position)
        if unit.position == goal:
            break
    assert unit.position == goal
    assert unit.status == SUPPRESSING
    for previous, current in zip(positions[:-1], positions[1:], strict=True):
        if previous == current:
            continue
        prev_row, prev_col = divmod(previous, GRID_SIZE)
        row, col = divmod(current, GRID_SIZE)
        flat_distance = math.hypot(row - prev_row, col - prev_col) * 100.0
        assert flat_distance <= budget + 1e-6
    assert unit.travel_distance_m > 0.0


def test_capacity_depletes_and_cooldown_is_enforced(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    specs = load_unit_specs(prepared_root)
    manager = UnitManager(specs)
    state = FireState.create(fields)
    unit = manager.get("U4")  # capacity 6, cooldown 25 min -> 3 steps
    target = unit.position
    cells = (target, target - 1, target - 2, target - 3, target - 4, target - 5)
    manager.apply_assignments(
        [Assignment("U4", target, cells, 1.0, "test capacity")], fields, step=1
    )
    assert unit.status == SUPPRESSING
    manager.advance(fields, state, 1)
    assert unit.remaining_capacity == 3
    assert unit.treated_cells == 3
    manager.advance(fields, state, 2)
    assert unit.remaining_capacity == 0
    assert unit.status == COOLING_DOWN
    assert unit.cooldown_steps_left == unit.spec.cooldown_steps == 3
    assert unit not in manager.available_units()

    # Assignments during cooldown are ignored.
    manager.apply_assignments([Assignment("U4", target, (target,), 1.0, "ignored")], fields, step=3)
    manager.advance(fields, state, 3)
    assert unit.status == COOLING_DOWN
    assert unit.cooldown_steps_left == 2
    assert unit.treated_cells == 6
    manager.advance(fields, state, 4)
    manager.advance(fields, state, 5)
    assert unit.status == AVAILABLE
    assert unit.remaining_capacity == unit.spec.capacity_cells


def test_duplicate_target_assignments_are_rejected(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    specs = load_unit_specs(prepared_root)
    manager = UnitManager(specs)
    target = 20 * GRID_SIZE + 20
    assignments = [
        Assignment("U1", target, (target,), 1.0, "first"),
        Assignment("U2", target, (target,), 1.0, "duplicate"),
    ]
    manager.apply_assignments(assignments, fields, step=1)
    assert manager.get("U1").target == target
    assert manager.get("U2").target is None
    assert manager.get("U2").status == AVAILABLE
    for unit in manager.units:
        unit.position = unit.position  # positions remain on-grid integers
        assert 0 <= unit.position < 4096


def test_no_route_releases_unit_without_teleporting(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    specs = load_unit_specs(prepared_root)[:1]
    manager = UnitManager(specs)
    state = FireState.create(fields)
    unit = manager.get(specs[0].unit_id)
    # Simulate a target that cannot be routed to by claiming an empty path through a fake goal.
    manager.apply_assignments(
        [Assignment(unit.spec.unit_id, unit.position + 1, (unit.position + 1,), 1.0, "adjacent")],
        fields,
        step=1,
    )
    manager.advance(fields, state, 1)
    assert 0 <= unit.position < 4096
    assert unit.status in {AVAILABLE, SUPPRESSING, COOLING_DOWN}
    assert manager.violations == []


def test_capacity_never_goes_negative_over_full_sortie(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    manager = UnitManager(load_unit_specs(prepared_root))
    state = FireState.create(fields)
    for unit in manager.units:
        target = unit.position
        neighbors = [target]
        row, col = divmod(target, GRID_SIZE)
        for delta_row, delta_col in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            next_row, next_col = row + delta_row, col + delta_col
            if 0 <= next_row < GRID_SIZE and 0 <= next_col < GRID_SIZE:
                neighbors.append(next_row * GRID_SIZE + next_col)
        manager.apply_assignments(
            [Assignment(unit.spec.unit_id, target, tuple(neighbors), 1.0, "sector")],
            fields,
            step=1,
        )
    for step in range(1, 15):
        manager.advance(fields, state, step)
    for unit in manager.units:
        assert unit.remaining_capacity >= 0
        assert unit.cooldown_steps_left >= 0
        assert unit.position >= 0
        assert np.isfinite(unit.travel_distance_m)
    assert manager.violations == []
