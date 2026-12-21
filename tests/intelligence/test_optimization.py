from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from fireline.intelligence.agents import UnitManager, load_unit_specs
from fireline.intelligence.benchmark import benchmark_strategies, run_strategy
from fireline.intelligence.optimization import (
    Assignment,
    OptimizationError,
    StrategyPlanner,
    solve_assignment,
    travel_cost_map,
)
from fireline.intelligence.simulation import FireState
from fireline.intelligence.world import GRID_SIZE, WeatherStep, load_terrain_fields


def test_hungarian_solver_finds_optimal_assignment() -> None:
    costs = np.array([[4.0, 1.0, 3.0], [2.0, 0.0, 5.0], [3.0, 2.0, 2.0]])
    pairs, report = solve_assignment(costs)
    assert report.solver == "hungarian"
    assert report.assigned == 3
    assert not report.fallback_used
    # Rows 0->1, 1->0, 2->2 gives cost 1 + 2 + 2 = 5, the minimum of all permutations.
    assert sorted(pairs) == [(0, 1), (1, 0), (2, 2)]
    assert report.elapsed_seconds >= 0.0


def test_greedy_fallback_keeps_unique_rows_and_columns() -> None:
    costs = np.array(
        [
            [1.0, 2.0, 3.0, 4.0],
            [1.1, 9.0, 8.0, 7.0],
            [5.0, 1.0, 2.0, 6.0],
            [4.0, 3.0, 1.0, 2.0],
        ]
    )
    forced_pairs, forced = solve_assignment(costs, force_greedy=True)
    assert forced.solver == "greedy_fallback"
    assert forced.fallback_used
    assert forced.assigned == 4
    assert len({row for row, _ in forced_pairs}) == 4
    assert len({col for _, col in forced_pairs}) == 4
    non_finite = costs.copy()
    non_finite[0, 0] = np.nan
    fallback_pairs, fallback = solve_assignment(non_finite)
    assert fallback.fallback_used
    assert fallback.solver == "greedy_fallback"
    assert 1 <= fallback.assigned <= 4
    assert len({row for row, _ in fallback_pairs}) == len(fallback_pairs)
    assert len({col for _, col in fallback_pairs}) == len(fallback_pairs)


def test_solver_handles_edge_cases() -> None:
    pairs, report = solve_assignment(np.zeros((0, 3)))
    assert pairs == []
    assert report.solver == "trivial"
    _, timed = solve_assignment(np.ones((2, 2)), budget_seconds=0.0)
    assert timed.solver in {"hungarian", "greedy_fallback"}
    with pytest.raises(OptimizationError):
        solve_assignment(np.zeros(3))


def test_travel_cost_map_respects_terrain(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    costs = travel_cost_map(fields, 0)
    assert costs.shape == (4096,)
    assert costs[0] == 0.0
    assert np.isfinite(costs).all()
    assert (costs >= 0.0).all()
    assert float(costs.max()) > 0.0

    # Doubling every terrain cost factor doubles every shortest-path cost.
    doubled = replace(fields, travel_cost_factor=fields.travel_cost_factor * 2.0)
    doubled_costs = travel_cost_map(doubled, 0)
    np.testing.assert_allclose(doubled_costs, costs * 2.0, rtol=1e-9, atol=1e-9)


def test_planner_assigns_only_available_units_within_capacity(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    manager = UnitManager(load_unit_specs(prepared_root))
    state = FireState.create(fields)
    active = np.zeros(4096, dtype=bool)
    center = 30 * GRID_SIZE + 30
    active[center] = True
    state.active[:] = active
    state.affected[:] = active
    state.status[center] = 1  # ACTIVE
    weather = WeatherStep(wind_speed_ms=6.0, wind_from_deg=0.0, temp_c=30.0, humidity_fraction=0.2)
    risk = np.zeros(4096)
    uncertainty = np.zeros(4096)
    planner = StrategyPlanner("optimized", fields)
    for step in (1, 2, 3):
        assignments = planner.plan(
            step, state, weather, manager, risk_map=risk, uncertainty=uncertainty
        )
        assert isinstance(assignments, list)
        ids = [item.unit_id for item in assignments]
        assert len(ids) == len(set(ids))
        targets = [item.target_index for item in assignments]
        assert len(targets) == len(set(targets))
        for item in assignments:
            assert isinstance(item, Assignment)
            unit = manager.get(item.unit_id)
            assert len(item.cells) <= unit.remaining_capacity
            assert item.target_index in item.cells
            for cell in item.cells:
                row, col = divmod(cell, GRID_SIZE)
                anchor_row, anchor_col = divmod(item.target_index, GRID_SIZE)
                assert max(abs(row - anchor_row), abs(col - anchor_col)) <= 2
        manager.apply_assignments(assignments, fields, step)
        manager.advance(fields, state, step)
    for unit in manager.units:
        assert unit.remaining_capacity >= 0
    assert manager.violations == []


def test_planners_react_to_risk_and_active_fire(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    state = FireState.create(fields)
    active = np.zeros(4096, dtype=bool)
    source = 10 * GRID_SIZE + 10
    active[source] = True
    state.active[:] = active
    state.affected[:] = active
    state.status[source] = 1
    weather = WeatherStep(wind_speed_ms=4.0, wind_from_deg=90.0, temp_c=25.0, humidity_fraction=0.4)

    none_planner = StrategyPlanner("none", fields)
    none_manager = UnitManager(load_unit_specs(prepared_root))
    assert none_planner.plan(1, state, weather, none_manager) == []

    risk = np.zeros(4096)
    hotspot = 50 * GRID_SIZE + 50
    risk[hotspot] = 0.95
    risk[hotspot + 1] = 0.9
    manager = UnitManager(load_unit_specs(prepared_root))
    optimized = StrategyPlanner("optimized", fields)
    assignments = optimized.plan(1, state, weather, manager, risk_map=risk)
    assert assignments
    selected = {item.target_index for item in assignments}
    assert hotspot in selected

    conventional_manager = UnitManager(load_unit_specs(prepared_root))
    conventional = StrategyPlanner("conventional", fields)
    conventional_assignments = conventional.plan(
        1, state, weather, conventional_manager, risk_map=risk
    )
    assert conventional_assignments
    # Conventional strategy acts on the active fire, not on the modelled risk hotspot.
    assert hotspot not in {item.target_index for item in conventional_assignments}


def test_unknown_strategy_is_rejected(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    with pytest.raises(OptimizationError):
        StrategyPlanner("oracle", fields)


def test_single_strategy_run_is_deterministic_and_consistent(prepared_root: Path) -> None:
    first = run_strategy(
        prepared_root, strategy="optimized", seed=2026, horizon_steps=4, record_trace=True
    )
    second = run_strategy(
        prepared_root, strategy="optimized", seed=2026, horizon_steps=4, record_trace=True
    )
    for key in (
        "final_affected",
        "newly_affected",
        "peak_active",
        "resource_consumption_cells",
        "travel_distance_m",
        "protected_burnable_cells",
    ):
        assert first[key] == second[key], key
    assert first["constraint_violations"] == 0
    assert first["final_affected"] >= first["initial_affected"]
    assert len(first["steps"]) == 4
    assert len(first["trace"]) == 5
    assert first["trace"][0]["step"] == 0
    assert first["trace"][-1]["step"] == 4
    assert first["seed"] == 2026


def test_benchmark_compares_strategies_with_common_seeds(prepared_root: Path) -> None:
    report = benchmark_strategies(
        prepared_root,
        cutoff_step=42,
        horizon_steps=4,
        seeds=(2026,),
        strategies=("none", "conventional", "optimized"),
        write_outputs=False,
        tag="test",
    )
    assert set(report["by_strategy"]) == {"none", "conventional", "optimized"}
    assert report["cutoff_step"] == 42
    assert report["seeds"] == [2026]
    assert report["common_random_numbers"] is True
    for payload in report["by_strategy"].values():
        assert payload["runs"] == 1
        assert payload["metrics"]["final_affected"]["mean"] >= 0.0
        assert payload["metrics"]["constraint_violations"]["mean"] == 0
        assert payload["metrics"]["constraint_violations"]["n"] == 1
    assert "optimized" in report["comparisons_vs_no_intervention"]
    optimized = report["comparisons_vs_no_intervention"]["optimized"]
    assert "burned_area_reduction_pct" in optimized
    assert len(optimized["paired_final_affected_difference"]) == 1
    assert report["total_elapsed_seconds"] >= 0.0
