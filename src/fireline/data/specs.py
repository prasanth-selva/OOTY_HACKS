"""Exact schemas discovered from the supplied competition archive."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TableSpec:
    columns: tuple[str, ...]
    required_integer: tuple[str, ...] = ()
    required_numeric: tuple[str, ...] = ()
    unique_key: tuple[str, ...] = ()


TABLE_SPECS: dict[str, TableSpec] = {
    "calibration_truth.csv": TableSpec(
        (
            "scenario_id",
            "cutoff_step",
            "cell_id",
            "burning_now",
            "affected_now",
            "new_affected_3",
            "new_affected_6",
            "burnable",
        ),
        (
            "cutoff_step",
            "burning_now",
            "affected_now",
            "new_affected_3",
            "new_affected_6",
            "burnable",
        ),
        unique_key=("scenario_id", "cutoff_step", "cell_id"),
    ),
    "checkpoints.csv": TableSpec(
        (
            "scenario_id",
            "cutoff_step",
            "cutoff_minute",
            "forecast_horizon_steps_1",
            "forecast_horizon_steps_2",
        ),
        ("cutoff_step", "cutoff_minute", "forecast_horizon_steps_1", "forecast_horizon_steps_2"),
        unique_key=("scenario_id", "cutoff_step"),
    ),
    "core_reference/historical_transitions.csv": TableSpec(
        (
            "scenario_id",
            "fuel_density",
            "moisture",
            "slope_deg",
            "wind_toward_target_ms",
            "distance_m",
            "ignited_next_step",
        ),
        ("scenario_id", "ignited_next_step"),
        ("fuel_density", "moisture", "slope_deg", "wind_toward_target_ms", "distance_m"),
    ),
    "core_reference/resources.csv": TableSpec(
        ("unit_id", "start_cell", "speed_m_per_min", "capacity_cells", "cooldown_min"),
        ("speed_m_per_min", "capacity_cells", "cooldown_min"),
        unique_key=("unit_id",),
    ),
    "core_reference/terrain.csv": TableSpec(
        (
            "cell_id",
            "x_m",
            "y_m",
            "elevation",
            "elevation_unit",
            "fuel_density",
            "fuel_moisture",
            "land_cover",
        ),
        ("x_m", "y_m"),
        ("elevation", "fuel_density", "fuel_moisture"),
        ("cell_id",),
    ),
    "core_reference/weather.csv": TableSpec(
        (
            "station_id",
            "hour",
            "x_m",
            "y_m",
            "wind_speed",
            "speed_unit",
            "wind_from_deg",
            "temp_c",
            "humidity_pct",
        ),
        ("hour", "x_m", "y_m"),
        ("wind_speed", "wind_from_deg", "temp_c", "humidity_pct"),
        ("station_id", "hour"),
    ),
    "scenario_catalog.csv": TableSpec(
        ("scenario_id", "split", "initial_step", "last_truth_step", "initial_ignition_cell"),
        ("initial_step", "last_truth_step"),
        unique_key=("scenario_id",),
    ),
    "sensor_sources.csv": TableSpec(
        ("source_id", "sensor_type", "thermal_units", "description"),
        unique_key=("source_id",),
    ),
    "thermal_packets.csv": TableSpec(
        (
            "scenario_id",
            "packet_id",
            "source_id",
            "cell_id",
            "event_step",
            "available_step",
            "thermal_value",
            "thermal_unit",
            "quality_hint",
        ),
        ("event_step", "available_step"),
        ("thermal_value", "quality_hint"),
        ("packet_id",),
    ),
    "weather_packets.csv": TableSpec(
        (
            "scenario_id",
            "packet_id",
            "station_id",
            "event_step",
            "available_step",
            "x_m",
            "y_m",
            "wind_speed",
            "speed_unit",
            "wind_from_deg",
            "temp_c",
            "humidity_pct",
        ),
        ("event_step", "available_step", "x_m", "y_m"),
        ("wind_speed", "wind_from_deg", "temp_c", "humidity_pct"),
        ("packet_id",),
    ),
}
