"""Leakage-safe spatial features for cell-level wildfire prediction."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.ndimage import distance_transform_edt, uniform_filter

GRID_SIZE = 64
CELL_COUNT = GRID_SIZE * GRID_SIZE

SPATIAL_FEATURES = (
    "time_since_ignition_steps",
    "ignition_distance_cells",
    "ignition_dx_cells",
    "ignition_dy_cells",
    "ignition_direction_x",
    "ignition_direction_y",
    "radial_speed_cells_per_step",
    "front_phase_046",
    "front_phase_050",
    "active_density_r1",
    "active_density_r2",
    "active_density_r4",
    "affected_density_r1",
    "affected_density_r2",
    "affected_density_r4",
    "thermal_density_r2",
    "coverage_density_r2",
    "distance_to_active_evidence",
    "distance_to_affected_evidence",
    "wind_aligned_active",
    "wind_cross_active",
    "elevation_gradient_x",
    "elevation_gradient_y",
    "outward_slope",
    "fuel_mean_r2",
    "fuel_continuity_r2",
    "moisture_mean_r2",
    "outward_moisture_gradient",
)


def _grid(values: pd.Series | np.ndarray) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    if array.size != CELL_COUNT:
        raise ValueError("spatial features require exactly 4,096 ordered cells")
    return array.reshape(GRID_SIZE, GRID_SIZE)


def _mean(grid: np.ndarray, radius: int) -> np.ndarray:
    size = 2 * radius + 1
    return uniform_filter(grid.astype(float), size=size, mode="constant", cval=0.0)


def _distance_to(mask: np.ndarray) -> np.ndarray:
    if not mask.any():
        return np.full(mask.shape, np.hypot(GRID_SIZE, GRID_SIZE), dtype=float)
    return distance_transform_edt(~mask)


def _wind_neighbor_features(
    active: np.ndarray, wind_sin: float, wind_cos: float
) -> tuple[np.ndarray, np.ndarray]:
    """Aggregate source cells aligned with meteorological wind-to direction.

    ``wind_sin``/``wind_cos`` encode where wind comes from. Propagation travels in the
    opposite direction. For each target cell, the movement vector is source -> target.
    """
    if not np.isfinite(wind_sin) or not np.isfinite(wind_cos):
        zeros = np.zeros_like(active, dtype=float)
        return zeros, zeros.copy()
    wind_to_x = -float(wind_sin)
    wind_to_y = -float(wind_cos)
    aligned = np.zeros_like(active, dtype=float)
    cross = np.zeros_like(active, dtype=float)
    weight_sum = np.zeros_like(active, dtype=float)
    for source_dr, source_dc in (
        (-1, -1),
        (-1, 0),
        (-1, 1),
        (0, -1),
        (0, 1),
        (1, -1),
        (1, 0),
        (1, 1),
    ):
        norm = np.hypot(source_dr, source_dc)
        movement_x = -source_dc / norm
        movement_y = -source_dr / norm
        dot = movement_x * wind_to_x + movement_y * wind_to_y
        along_weight = max(dot, 0.0)
        cross_weight = 1.0 - abs(dot)
        source_rows = slice(max(0, -source_dr), min(GRID_SIZE, GRID_SIZE - source_dr))
        source_cols = slice(max(0, -source_dc), min(GRID_SIZE, GRID_SIZE - source_dc))
        target_rows = slice(max(0, source_dr), min(GRID_SIZE, GRID_SIZE + source_dr))
        target_cols = slice(max(0, source_dc), min(GRID_SIZE, GRID_SIZE + source_dc))
        source = active[source_rows, source_cols]
        aligned[target_rows, target_cols] += along_weight * source
        cross[target_rows, target_cols] += cross_weight * source
        weight_sum[target_rows, target_cols] += 1.0
    valid = weight_sum > 0
    aligned[valid] /= weight_sum[valid]
    cross[valid] /= weight_sum[valid]
    return aligned, cross


def engineer_spatial_features(
    frame: pd.DataFrame,
    ignition_cell_index: int,
    initial_step: int = 0,
) -> pd.DataFrame:
    """Add features computable from evidence available at one checkpoint.

    The caller must pass one scenario/checkpoint ordered by numeric cell id. No truth
    labels are accepted, which makes this function usable unchanged for blind inference.
    """
    ordered = frame.copy()
    if len(ordered) != CELL_COUNT:
        raise ValueError("one scenario/checkpoint must contain exactly 4,096 cells")
    indices = ordered["cell_id"].str.removeprefix("C").astype(int).to_numpy()
    if not np.array_equal(indices, np.arange(CELL_COUNT)):
        raise ValueError("spatial feature input must be ordered C0000 through C4095")
    cutoff_values = ordered["cutoff_step"].unique()
    if len(cutoff_values) != 1:
        raise ValueError("spatial feature input must contain exactly one cutoff")
    cutoff = int(cutoff_values[0])
    elapsed = max(cutoff - int(initial_step), 1)

    rows, cols = np.indices((GRID_SIZE, GRID_SIZE))
    ignition_row, ignition_col = divmod(int(ignition_cell_index), GRID_SIZE)
    dy = rows - ignition_row
    dx = cols - ignition_col
    distance = np.hypot(dx, dy)
    safe_distance = np.maximum(distance, 1.0)
    direction_x = dx / safe_distance
    direction_y = dy / safe_distance

    active = _grid(ordered["active_probability"])
    affected = _grid(ordered["affected_probability"])
    thermal = _grid(ordered["thermal_current"])
    coverage = _grid(ordered["sensor_coverage"])
    fuel = _grid(ordered["fuel_density"].fillna(ordered["fuel_density"].median()))
    moisture = _grid(ordered["fuel_moisture"].fillna(ordered["fuel_moisture"].median()))
    elevation = _grid(ordered["elevation"].fillna(ordered["elevation"].median()))
    burnable = (_grid(ordered["land_cover"].ne("rock").astype(float)) > 0).astype(float)

    elevation_grad_y, elevation_grad_x = np.gradient(elevation, 100.0)
    moisture_grad_y, moisture_grad_x = np.gradient(moisture, 100.0)
    outward_slope = elevation_grad_x * direction_x + elevation_grad_y * direction_y
    outward_moisture = moisture_grad_x * direction_x + moisture_grad_y * direction_y
    active_evidence = (active >= 0.08) & (coverage > 0) & (burnable > 0)
    affected_evidence = (affected >= 0.08) & (burnable > 0)
    wind_sin = float(ordered["wind_from_sin"].iloc[0])
    wind_cos = float(ordered["wind_from_cos"].iloc[0])
    wind_aligned, wind_cross = _wind_neighbor_features(active, wind_sin, wind_cos)

    values: dict[str, np.ndarray | float] = {
        "time_since_ignition_steps": float(elapsed),
        "ignition_distance_cells": distance,
        "ignition_dx_cells": dx,
        "ignition_dy_cells": dy,
        "ignition_direction_x": direction_x,
        "ignition_direction_y": direction_y,
        "radial_speed_cells_per_step": distance / elapsed,
        "front_phase_046": distance - 0.46 * elapsed,
        "front_phase_050": distance - 0.50 * elapsed,
        "active_density_r1": _mean(active, 1),
        "active_density_r2": _mean(active, 2),
        "active_density_r4": _mean(active, 4),
        "affected_density_r1": _mean(affected, 1),
        "affected_density_r2": _mean(affected, 2),
        "affected_density_r4": _mean(affected, 4),
        "thermal_density_r2": _mean(thermal, 2),
        "coverage_density_r2": _mean(coverage, 2),
        "distance_to_active_evidence": _distance_to(active_evidence),
        "distance_to_affected_evidence": _distance_to(affected_evidence),
        "wind_aligned_active": wind_aligned,
        "wind_cross_active": wind_cross,
        "elevation_gradient_x": elevation_grad_x,
        "elevation_gradient_y": elevation_grad_y,
        "outward_slope": outward_slope,
        "fuel_mean_r2": _mean(fuel, 2),
        "fuel_continuity_r2": _mean((fuel >= 0.25).astype(float) * burnable, 2),
        "moisture_mean_r2": _mean(moisture, 2),
        "outward_moisture_gradient": outward_moisture,
    }
    for name, value in values.items():
        if np.isscalar(value):
            ordered[name] = float(value)
        else:
            ordered[name] = np.asarray(value, dtype=float).ravel()
    return ordered
