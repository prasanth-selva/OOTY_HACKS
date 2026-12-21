from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from fireline.intelligence.simulation import (
    ACTIVE,
    BURNED,
    UNAFFECTED,
    UNBURNABLE,
    FireSimulator,
    FireState,
    SimConfig,
    fit_transition_calibration,
    initial_state_from_truth,
    run_simulation,
)
from fireline.intelligence.world import (
    CELL_COUNT,
    GRID_SIZE,
    TerrainFields,
    WeatherStep,
    load_terrain_fields,
    reference_weather_series,
)


def synthetic_fields(fuel: float = 0.65, moisture: float = 0.2) -> TerrainFields:
    return TerrainFields(
        cell_ids=tuple(f"C{index:04d}" for index in range(CELL_COUNT)),
        elevation_m=np.full(CELL_COUNT, 1200.0),
        slope_deg=np.zeros(CELL_COUNT),
        fuel_density=np.full(CELL_COUNT, fuel),
        fuel_moisture=np.full(CELL_COUNT, moisture),
        land_cover=np.full(CELL_COUNT, "forest"),
        burnable=np.ones(CELL_COUNT, dtype=bool),
        fuel_factor=np.ones(CELL_COUNT),
        travel_cost_factor=np.ones(CELL_COUNT),
    )


EAST_WIND = WeatherStep(wind_speed_ms=12.0, wind_from_deg=270.0, temp_c=28.0, humidity_fraction=0.2)
WEST_WIND = WeatherStep(wind_speed_ms=12.0, wind_from_deg=90.0, temp_c=28.0, humidity_fraction=0.2)
CALM = WeatherStep(wind_speed_ms=0.0, wind_from_deg=0.0, temp_c=28.0, humidity_fraction=0.2)


def test_seeded_simulation_is_deterministic(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    calibration = fit_transition_calibration(prepared_root)
    truth = pd.read_parquet(prepared_root / "datasets" / "processed" / "calibration_truth.parquet")
    active, affected = initial_state_from_truth(fields, truth, 42)
    weather = reference_weather_series(prepared_root, 42, 12)
    config = SimConfig(seed=77)
    first, first_state = run_simulation(
        fields, calibration, active, affected, weather, horizon_steps=8, config=config
    )
    second, second_state = run_simulation(
        fields, calibration, active, affected, weather, horizon_steps=8, config=config
    )
    assert first.final_affected == second.final_affected
    assert first.steps == second.steps
    np.testing.assert_array_equal(first_state.status, second_state.status)

    other, _ = run_simulation(
        fields, calibration, active, affected, weather, horizon_steps=8, config=SimConfig(seed=78)
    )
    assert other.steps != first.steps or other.final_affected != first.final_affected


def test_state_invariants_and_grid_boundaries(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    calibration = fit_transition_calibration(prepared_root)
    active = np.zeros(CELL_COUNT, dtype=bool)
    active[0] = True  # corner cell exercises boundary slicing
    result, state = run_simulation(
        fields,
        calibration,
        active,
        active,
        [EAST_WIND] * 6,
        horizon_steps=6,
        config=SimConfig(seed=1),
        record_trace=False,
    )
    assert set(np.unique(state.status)).issubset({UNAFFECTED, ACTIVE, BURNED, UNBURNABLE})
    assert not state.affected[~fields.burnable].any()
    affected_counts = [step.affected_cells for step in result.steps]
    assert affected_counts == sorted(affected_counts)
    assert result.final_affected == int(state.affected.sum())
    assert result.final_active == int(state.active.sum())
    assert result.final_affected == result.final_active + int((state.status == BURNED).sum())
    assert result.steps[-1].newly_affected == result.newly_affected


def test_wind_direction_steers_spread() -> None:
    fields = synthetic_fields()
    simulator = FireSimulator(fields, _identity_calibration(), SimConfig(spread_bias=0.6, seed=5))
    source = 32 * GRID_SIZE + 32

    def centroid_column(weather: WeatherStep) -> float:
        state = FireState.create(fields, active=_single(source), affected=_single(source))
        rng = np.random.default_rng(11)
        for _ in range(5):
            simulator.advance(state, weather, rng)
        rows, cols = np.unravel_index(np.flatnonzero(state.affected), (GRID_SIZE, GRID_SIZE))
        return float(cols.mean())

    east = centroid_column(EAST_WIND)
    west = centroid_column(WEST_WIND)
    calm = centroid_column(CALM)
    assert east > 32.3
    assert west < 31.7
    assert abs(calm - 32.0) < abs(east - 32.0)


def test_slope_fuel_moisture_and_weather_change_ignition_probability() -> None:
    moist = synthetic_fields(fuel=0.6, moisture=0.1)
    wet = synthetic_fields(fuel=0.6, moisture=0.5)
    dense = synthetic_fields(fuel=0.85, moisture=0.1)
    hot_dry = WeatherStep(wind_speed_ms=0.0, wind_from_deg=0.0, temp_c=38.0, humidity_fraction=0.1)
    cool_humid = WeatherStep(
        wind_speed_ms=0.0, wind_from_deg=0.0, temp_c=10.0, humidity_fraction=0.8
    )
    source = 32 * GRID_SIZE + 32

    def probability(fields: TerrainFields, weather: WeatherStep) -> float:
        simulator = FireSimulator(fields, _identity_calibration(), SimConfig(seed=5))
        state = FireState.create(fields, active=_single(source), affected=_single(source))
        return float(
            simulator.ignition_probability(state.active, state.suppression, weather)[source + 1]
        )

    dry_p = probability(moist, CALM)
    assert probability(dense, CALM) > dry_p
    assert probability(wet, CALM) < dry_p
    assert probability(moist, hot_dry) > probability(moist, cool_humid)

    # Elevation decreasing to the east makes eastward spread run downhill; flat ground is neutral.
    east_down = synthetic_fields()
    grid = np.full((GRID_SIZE, GRID_SIZE), 3000.0)
    grid -= np.arange(GRID_SIZE)[None, :] * 20.0
    east_down = TerrainFields(
        cell_ids=east_down.cell_ids,
        elevation_m=grid.ravel(),
        slope_deg=east_down.slope_deg,
        fuel_density=east_down.fuel_density,
        fuel_moisture=east_down.fuel_moisture,
        land_cover=east_down.land_cover,
        burnable=east_down.burnable,
        fuel_factor=east_down.fuel_factor,
        travel_cost_factor=east_down.travel_cost_factor,
    )
    flat_p = probability(moist, CALM)
    downhill_p = probability(east_down, CALM)
    assert downhill_p < flat_p


def test_suppression_blocks_spread_and_extinguishes_active_fire() -> None:
    fields = synthetic_fields()
    simulator = FireSimulator(fields, _identity_calibration(), SimConfig(spread_bias=0.8, seed=9))
    source = 32 * GRID_SIZE + 32
    rng = np.random.default_rng(3)
    unprotected = FireState.create(fields, active=_single(source), affected=_single(source))
    for _ in range(4):
        simulator.advance(unprotected, EAST_WIND, rng)
    assert int(unprotected.affected.sum()) > 1

    state = FireState.create(fields, active=_single(source), affected=_single(source))
    ring = _neighbors(source)
    state.suppression[ring] = 1.0
    state.suppression[source] = 1.0
    for _ in range(4):
        simulator.advance(state, EAST_WIND, np.random.default_rng(3))
    assert int(state.affected.sum()) == 1
    assert state.status[source] == BURNED


def test_burned_cells_do_not_reburn(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    calibration = fit_transition_calibration(prepared_root)
    active = np.zeros(CELL_COUNT, dtype=bool)
    active[32 * GRID_SIZE + 32] = True
    state = FireState.create(fields, active=active, affected=active)
    simulator = FireSimulator(
        fields, calibration, SimConfig(burn_duration_steps=2, spread_bias=1.0, seed=4)
    )
    burned_seen = np.zeros(CELL_COUNT, dtype=bool)
    rng = np.random.default_rng(4)
    for _ in range(10):
        simulator.advance(state, CALM, rng)
        reburned = burned_seen & state.active
        assert not reburned.any()
        burned_seen |= state.status == BURNED
    assert burned_seen.any()


def test_forecast_probabilities_obey_logical_constraints() -> None:
    fields = synthetic_fields()
    simulator = FireSimulator(fields, _identity_calibration(), SimConfig(seed=3))
    rng = np.random.default_rng(8)
    active = (rng.random(CELL_COUNT) < 0.03).astype(float)
    affected = np.maximum(active, (rng.random(CELL_COUNT) < 0.1).astype(float))
    forecast = simulator.forecast_probabilities(
        active, affected, [EAST_WIND] * 6, members=6, seed=21, horizon_steps=6
    )
    for values in forecast.values():
        assert values.shape == (CELL_COUNT,)
        assert np.isfinite(values).all()
        assert ((values >= 0.0) & (values <= 1.0)).all()
    assert (forecast["active_now"] <= forecast["affected_now"] + 1e-12).all()
    assert (forecast["new_30m"] <= forecast["new_60m"] + 1e-12).all()
    assert (forecast["new_60m"] <= 1.0 - forecast["affected_now"] + 1e-12).all()
    assert (forecast["new_60m"][affected > 0.99] == 0.0).all()

    repeated = simulator.forecast_probabilities(
        active, affected, [EAST_WIND] * 6, members=6, seed=21, horizon_steps=6
    )
    for key, values in forecast.items():
        np.testing.assert_array_equal(values, repeated[key])

    empty = simulator.forecast_probabilities(
        np.zeros(CELL_COUNT), np.zeros(CELL_COUNT), [EAST_WIND] * 6, members=4, seed=1
    )
    assert empty["new_60m"].max() == 0.0
    assert empty["affected_now"].max() == 0.0


def test_default_physics_calibration_tracks_cal01_growth(prepared_root: Path) -> None:
    fields = load_terrain_fields(prepared_root)
    calibration = fit_transition_calibration(prepared_root)
    truth = pd.read_parquet(prepared_root / "datasets" / "processed" / "calibration_truth.parquet")
    active, affected = initial_state_from_truth(fields, truth, 42)
    weather = reference_weather_series(prepared_root, 42, 12)
    result, _ = run_simulation(
        fields,
        calibration,
        active,
        affected,
        weather,
        horizon_steps=12,
        config=SimConfig(seed=2026),
        record_trace=False,
    )
    expected = int(truth.loc[truth["cutoff_step"].eq(54), "affected_now"].sum())
    relative_error = abs(result.final_affected - expected) / expected
    assert relative_error < 0.15


def test_invalid_simulation_inputs_are_rejected(prepared_root: Path) -> None:
    import pytest

    from fireline.intelligence.simulation import SimulationError

    fields = load_terrain_fields(prepared_root)
    calibration = fit_transition_calibration(prepared_root)
    active = np.zeros(CELL_COUNT, dtype=bool)
    with pytest.raises(SimulationError):
        run_simulation(
            fields, calibration, active, active, [], horizon_steps=4, config=SimConfig(seed=1)
        )
    with pytest.raises(SimulationError):
        SimConfig(burn_duration_steps=0).validate()
    with pytest.raises(SimulationError):
        run_simulation(
            fields, calibration, active, active, [CALM], horizon_steps=0, config=SimConfig(seed=1)
        )


def _identity_calibration():
    from fireline.intelligence.simulation import TransitionCalibration

    return TransitionCalibration(
        intercept=-1.186,
        fuel_density=3.065,
        moisture=-4.92,
        slope_deg=0.045,
        wind_toward_ms=0.122,
        distance_m=-0.0088,
        training_rows=1,
        training_brier=0.0,
        fit_seconds=0.0,
    )


def _single(index: int) -> np.ndarray:
    mask = np.zeros(CELL_COUNT, dtype=bool)
    mask[index] = True
    return mask


def _neighbors(index: int) -> list[int]:
    row, col = divmod(index, GRID_SIZE)
    result = []
    for delta_row in (-1, 0, 1):
        for delta_col in (-1, 0, 1):
            if delta_row == 0 and delta_col == 0:
                continue
            next_row, next_col = row + delta_row, col + delta_col
            if 0 <= next_row < GRID_SIZE and 0 <= next_col < GRID_SIZE:
                result.append(next_row * GRID_SIZE + next_col)
    return result
