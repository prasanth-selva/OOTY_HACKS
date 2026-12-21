"""Reproducible intervention-strategy benchmarking with common random numbers."""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from fireline.intelligence.agents import UnitManager, load_unit_specs
from fireline.intelligence.blackout import reconstruct_checkpoint
from fireline.intelligence.optimization import STRATEGIES, StrategyPlanner
from fireline.intelligence.simulation import (
    FireSimulator,
    FireState,
    SimConfig,
    TransitionCalibration,
    fit_transition_calibration,
    initial_state_from_truth,
    run_simulation,
    sample_initial_state_from_reconstruction,
)
from fireline.intelligence.world import (
    TerrainFields,
    apply_wind_shift,
    load_terrain_fields,
    packet_weather_series,
    reference_weather_series,
)

DEFAULT_SEEDS = (2026, 2027, 2028, 2029, 2030)
DEFAULT_HORIZON_STEPS = 30


class BenchmarkError(ValueError):
    """Raised for invalid benchmark configurations."""


def _reconstruction_state(
    root: Path,
    fields: TerrainFields,
    scenario_id: str,
    cutoff_step: int,
    seed: int,
    blackout_sources: list[str] | None = None,
    blackout_window: tuple[int, int] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    processed = root / "datasets" / "processed"
    terrain = pd.read_parquet(processed / "core_reference__terrain.parquet")
    thermal = pd.read_parquet(processed / "thermal_packets.parquet")
    weather = pd.read_parquet(processed / "weather_packets.parquet")
    if blackout_sources:
        thermal = thermal.loc[~thermal["source_id"].isin(blackout_sources)]
    if blackout_window is not None:
        start, end = blackout_window
        window_mask = thermal["event_step"].between(start, end)
        thermal = thermal.loc[~window_mask]
    reconstruction = reconstruct_checkpoint(terrain, thermal, weather, scenario_id, cutoff_step)
    rng = np.random.default_rng(seed)
    return sample_initial_state_from_reconstruction(
        fields,
        reconstruction["active_probability"].to_numpy(dtype=float),
        reconstruction["affected_probability"].to_numpy(dtype=float),
        rng,
    )


def make_risk_provider(
    fields: TerrainFields,
    calibration: TransitionCalibration,
    weather_series: list[Any],
    replan_interval: int = 3,
    members: int = 6,
    forecast_horizon: int = 6,
):
    """Cached physics-ensemble risk provider used by the optimised planner."""
    cache: dict[str, Any] = {
        "bucket_step": None,
        "risk": None,
        "uncertainty": None,
        "weather": None,
    }

    def provider(step: int, state: FireState, weather: Any) -> tuple[np.ndarray, np.ndarray]:
        previous_weather = cache["weather"]
        weather_changed = False
        if previous_weather is not None:
            angle_gap = abs(
                (weather.wind_from_deg - previous_weather.wind_from_deg + 180) % 360 - 180
            )
            weather_changed = (
                angle_gap > 30.0
                or abs(weather.wind_speed_ms - previous_weather.wind_speed_ms) > 3.0
            )
        stale = (
            cache["bucket_step"] is None
            or step - int(cache["bucket_step"]) >= replan_interval
            or weather_changed
        )
        if not stale:
            return cache["risk"], cache["uncertainty"]
        start = max(0, min(step - 1, len(weather_series) - 1))
        window = list(weather_series[start : start + forecast_horizon])
        while len(window) < forecast_horizon:
            window.append(window[-1] if window else weather)
        simulator = FireSimulator(fields, calibration, SimConfig(seed=9000 + step))
        forecast = simulator.forecast_probabilities(
            state.active.astype(float),
            state.affected.astype(float),
            window,
            members=members,
            seed=9100 + step,
            horizon_steps=forecast_horizon,
        )
        risk = forecast["new_60m"]
        uncertainty = 2.0 * np.sqrt(risk * (1.0 - risk))
        cache.update(bucket_step=step, risk=risk, uncertainty=uncertainty, weather=weather)
        return risk, uncertainty

    return provider


def run_strategy(
    project_root: Path,
    scenario_id: str = "CAL01",
    cutoff_step: int = 42,
    strategy: str = "none",
    seed: int = 2026,
    horizon_steps: int = DEFAULT_HORIZON_STEPS,
    initial_mode: str = "truth",
    weather_source: str = "reference",
    wind_shift: dict[str, Any] | None = None,
    blackout_sources: list[str] | None = None,
    blackout_window: tuple[int, int] | None = None,
    config: SimConfig | None = None,
    fields: TerrainFields | None = None,
    calibration: TransitionCalibration | None = None,
    specim_unit_specs: list[Any] | None = None,
    record_trace: bool = False,
    progress_callback: Any | None = None,
) -> dict[str, Any]:
    """Run one strategy from one initial state with one seed."""
    if strategy not in STRATEGIES:
        raise BenchmarkError(f"unknown strategy {strategy!r}")
    if initial_mode not in {"truth", "reconstruction"}:
        raise BenchmarkError("initial_mode must be 'truth' or 'reconstruction'")
    if weather_source not in {"reference", "packets"}:
        raise BenchmarkError("weather_source must be 'reference' or 'packets'")
    root = Path(project_root).resolve()
    fields = fields or load_terrain_fields(root)
    calibration = calibration or fit_transition_calibration(root)
    config = config or SimConfig(seed=seed)
    if initial_mode == "truth":
        if scenario_id != "CAL01":
            raise BenchmarkError("truth initialisation is only authorised for CAL01")
        truth = pd.read_parquet(root / "datasets" / "processed" / "calibration_truth.parquet")
        active, affected = initial_state_from_truth(fields, truth, cutoff_step)
    else:
        active, affected = _reconstruction_state(
            root,
            fields,
            scenario_id,
            cutoff_step,
            seed,
            blackout_sources=blackout_sources,
            blackout_window=blackout_window,
        )
    series_length = horizon_steps + 6
    if weather_source == "reference":
        weather_series = reference_weather_series(root, cutoff_step, series_length)
    else:
        weather_series = packet_weather_series(root, scenario_id, cutoff_step, series_length)
    if wind_shift:
        weather_series = apply_wind_shift(
            weather_series,
            at_offset=max(0, int(wind_shift["at_offset"])),
            wind_from_deg=float(wind_shift["wind_from_deg"]),
            wind_speed_ms=float(wind_shift["wind_speed_ms"]),
        )

    unit_manager: UnitManager | None = None
    planner: StrategyPlanner | None = None
    risk_provider = None
    if strategy != "none":
        specs = specim_unit_specs or load_unit_specs(root)
        unit_manager = UnitManager(specs)
        planner = StrategyPlanner(strategy, fields)
        if strategy == "optimized":
            risk_provider = make_risk_provider(fields, calibration, weather_series)

    before_weather_steps = [asdict(item) for item in weather_series[:horizon_steps]]
    result, final_state = run_simulation(
        fields,
        calibration,
        active,
        affected,
        weather_series,
        horizon_steps=horizon_steps,
        config=config,
        unit_manager=unit_manager,
        planner=planner,
        scenario_id=scenario_id,
        cutoff_step=cutoff_step,
        strategy=strategy,
        risk_provider=risk_provider,
        record_trace=record_trace,
        progress_callback=progress_callback,
    )
    unit_metrics = (
        unit_manager.metrics()
        if unit_manager is not None
        else {
            "unit_count": 0,
            "resource_consumption_cells": 0,
            "travel_distance_m": 0.0,
            "total_capacity_cells": 0,
            "utilization_fraction": 0.0,
            "constraint_violations": 0,
            "reassignments": 0,
            "units": [],
        }
    )
    initial_burnable_unburned = int((fields.burnable & ~affected).sum())
    final_affected_mask = final_state.affected
    newly_affected_burnable = int((fields.burnable & final_affected_mask & ~affected).sum())
    protected_burnable = int((fields.burnable & ~affected & ~final_affected_mask).sum())
    treated_log = unit_manager.treated_log if unit_manager is not None else []
    protected_treated = sum(
        1 for entry in treated_log if not final_affected_mask[entry["cell_index"]]
    )
    treated_unique = len({entry["cell_index"] for entry in treated_log})
    coordination_efficiency = float(protected_treated / len(treated_log)) if treated_log else 0.0
    if unit_manager is not None:
        for unit in unit_manager.units:
            if unit.remaining_capacity < 0:
                unit_manager.violations.append(f"negative capacity for {unit.spec.unit_id}")
            if unit.cooldown_steps_left < 0:
                unit_manager.violations.append(f"negative cooldown for {unit.spec.unit_id}")
    summary: dict[str, Any] = {
        "scenario_id": scenario_id,
        "cutoff_step": cutoff_step,
        "strategy": strategy,
        "seed": seed,
        "horizon_steps": horizon_steps,
        "initial_mode": initial_mode,
        "weather_source": weather_source,
        "wind_shift": wind_shift,
        "blackout_sources": blackout_sources,
        "blackout_window": blackout_window,
        "initial_active": result.initial_active,
        "initial_affected": result.initial_affected,
        "initial_burnable_unburned": initial_burnable_unburned,
        "final_active": result.final_active,
        "final_affected": result.final_affected,
        "newly_affected": result.newly_affected,
        "peak_active": result.peak_active,
        "containment_step": result.containment_step,
        "containment_minutes": (
            result.containment_step * 10 if result.containment_step is not None else None
        ),
        "protected_burnable_cells": protected_burnable,
        "newly_affected_burnable_cells": newly_affected_burnable,
        "resource_consumption_cells": unit_metrics["resource_consumption_cells"],
        "treated_unique_cells": treated_unique,
        "protected_treated_cells": int(protected_treated),
        "travel_distance_m": unit_metrics["travel_distance_m"],
        "coordination_efficiency": round(coordination_efficiency, 4),
        "utilization_fraction": unit_metrics["utilization_fraction"],
        "constraint_violations": unit_metrics["constraint_violations"],
        "reassignments": unit_metrics["reassignments"],
        "elapsed_seconds": result.elapsed_seconds,
        "weather": before_weather_steps,
        "units": unit_metrics["units"],
        "steps": [asdict(step) for step in result.steps],
        "config": {
            "burn_duration_steps": config.burn_duration_steps,
            "spread_bias": config.spread_bias,
            "environment_weight": config.environment_weight,
            "random_seed": config.seed,
        },
    }
    if record_trace:
        summary["trace"] = result.trace
    return summary


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = [
        "final_affected",
        "newly_affected",
        "peak_active",
        "final_active",
        "protected_burnable_cells",
        "resource_consumption_cells",
        "travel_distance_m",
        "coordination_efficiency",
        "utilization_fraction",
        "constraint_violations",
        "containment_step",
    ]
    result: dict[str, Any] = {"runs": len(rows), "metrics": {}}
    for metric in metrics:
        values = [row[metric] for row in rows if row[metric] is not None]
        if not values:
            result["metrics"][metric] = {"mean": None, "std": None, "min": None, "max": None}
            continue
        array = np.asarray(values, dtype=float)
        result["metrics"][metric] = {
            "mean": float(array.mean()),
            "std": float(array.std(ddof=0)),
            "min": float(array.min()),
            "max": float(array.max()),
            "n": int(len(values)),
        }
    result["runs"] = len(rows)
    return result


def benchmark_strategies(
    project_root: Path,
    cutoff_step: int = 42,
    horizon_steps: int = DEFAULT_HORIZON_STEPS,
    seeds: tuple[int, ...] = DEFAULT_SEEDS,
    strategies: tuple[str, ...] = STRATEGIES,
    wind_shift: dict[str, Any] | None = None,
    initial_mode: str = "truth",
    tag: str = "nominal",
    write_outputs: bool = True,
) -> dict[str, Any]:
    """Compare strategies with common random numbers and save measured evidence."""
    root = Path(project_root).resolve()
    start = time.perf_counter()
    fields = load_terrain_fields(root)
    calibration = fit_transition_calibration(root)
    unit_specs = load_unit_specs(root)
    runs: list[dict[str, Any]] = []
    for strategy in strategies:
        for seed in seeds:
            runs.append(
                run_strategy(
                    root,
                    scenario_id="CAL01",
                    cutoff_step=cutoff_step,
                    strategy=strategy,
                    seed=seed,
                    horizon_steps=horizon_steps,
                    initial_mode=initial_mode,
                    wind_shift=wind_shift,
                    fields=fields,
                    calibration=calibration,
                    specim_unit_specs=unit_specs,
                )
            )
    by_strategy: dict[str, Any] = {}
    for strategy in strategies:
        subset = [row for row in runs if row["strategy"] == strategy]
        by_strategy[strategy] = _aggregate(subset)
    baseline = by_strategy.get("none", {}).get("metrics", {}).get("final_affected", {}).get("mean")
    comparisons: dict[str, Any] = {}
    for strategy in strategies:
        if strategy == "none" or baseline in (None, 0):
            continue
        final_mean = by_strategy[strategy]["metrics"]["final_affected"]["mean"]
        protected_mean = by_strategy[strategy]["metrics"]["protected_burnable_cells"]["mean"]
        base_protected = by_strategy["none"]["metrics"]["protected_burnable_cells"]["mean"]
        comparisons[strategy] = {
            "burned_area_change_pct": float((final_mean - baseline) / baseline * 100.0),
            "burned_area_reduction_pct": float((baseline - final_mean) / baseline * 100.0),
            "protected_area_gain_cells": float(protected_mean - base_protected),
            "paired_final_affected_difference": [
                {
                    "seed": seed,
                    "none": next(
                        r["final_affected"]
                        for r in runs
                        if r["strategy"] == "none" and r["seed"] == seed
                    ),
                    "strategy": next(
                        r["final_affected"]
                        for r in runs
                        if r["strategy"] == strategy and r["seed"] == seed
                    ),
                }
                for seed in seeds
            ],
        }
    report: dict[str, Any] = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tag": tag,
        "scenario_id": "CAL01",
        "cutoff_step": cutoff_step,
        "horizon_steps": horizon_steps,
        "horizon_minutes": horizon_steps * 10,
        "seeds": list(seeds),
        "common_random_numbers": True,
        "initial_mode": initial_mode,
        "wind_shift": wind_shift,
        "calibration": asdict(calibration),
        "units": [asdict(spec) for spec in unit_specs],
        "by_strategy": by_strategy,
        "comparisons_vs_no_intervention": comparisons,
        "total_elapsed_seconds": time.perf_counter() - start,
        "notes": [
            "Synthetic benchmark on CAL01; not a real-world containment prediction.",
            "Optimised assignment is a bounded receding-horizon heuristic, not a proven "
            "global optimum.",
            "All strategies share identical initial state, weather, calibration, and random seeds.",
        ],
    }
    if write_outputs:
        outputs = root / "outputs" / "benchmarks"
        outputs.mkdir(parents=True, exist_ok=True)
        (outputs / f"benchmark_{tag}.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n"
        )
        flat_runs = [
            {
                key: value
                for key, value in row.items()
                if key
                not in {
                    "weather",
                    "units",
                    "steps",
                    "trace",
                    "wind_shift",
                    "blackout_sources",
                    "blackout_window",
                    "config",
                }
            }
            | {
                "wind_shift_json": json.dumps(row["wind_shift"], sort_keys=True),
                "tag": tag,
            }
            for row in runs
        ]
        pd.DataFrame(flat_runs).to_csv(outputs / f"benchmark_{tag}_runs.csv", index=False)
        evaluation = root / "evaluation"
        evaluation.mkdir(parents=True, exist_ok=True)
        (evaluation / f"strategy_benchmark_{tag}.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n"
        )
    return report
