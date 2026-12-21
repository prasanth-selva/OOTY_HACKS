"""Leakage-safe hidden-state reconstruction for THE BLACKOUT."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from fireline.data.pipeline import available_at_checkpoint

GRID_SIZE = 64
CELL_COUNT = GRID_SIZE * GRID_SIZE
THERMAL_AGE_SCALE_STEPS = 12.0
WEATHER_AGE_SCALE_STEPS = 12.0
AGREEMENT_SCALE = 0.25
LONE_SOURCE_RELIABILITY_CAP = 0.60


class ReconstructionError(ValueError):
    """Raised when processed inputs cannot support a valid reconstruction."""


def _validate_terrain(terrain: pd.DataFrame) -> pd.DataFrame:
    required = {
        "cell_id",
        "x_m",
        "y_m",
        "elevation",
        "fuel_density",
        "fuel_moisture",
        "land_cover",
    }
    if not required.issubset(terrain.columns):
        raise ReconstructionError(f"terrain is missing {sorted(required - set(terrain.columns))}")
    if len(terrain) != CELL_COUNT or terrain["cell_id"].nunique() != CELL_COUNT:
        raise ReconstructionError("terrain must contain exactly 4,096 unique cells")
    ordered = terrain.copy()
    ordered["cell_index"] = ordered["cell_id"].str.removeprefix("C").astype(int)
    if set(ordered["cell_index"]) != set(range(CELL_COUNT)):
        raise ReconstructionError("terrain cell IDs must cover C0000 through C4095")
    return ordered.sort_values("cell_index").reset_index(drop=True)


def _neighbor_average(values: np.ndarray, observed: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    grid = values.reshape(GRID_SIZE, GRID_SIZE)
    mask = observed.reshape(GRID_SIZE, GRID_SIZE).astype(float)
    total = np.zeros_like(grid, dtype=float)
    count = np.zeros_like(grid, dtype=float)
    for row_offset, column_offset in (
        (-1, -1),
        (-1, 0),
        (-1, 1),
        (0, -1),
        (0, 1),
        (1, -1),
        (1, 0),
        (1, 1),
    ):
        source_rows = slice(max(0, -row_offset), min(GRID_SIZE, GRID_SIZE - row_offset))
        source_columns = slice(max(0, -column_offset), min(GRID_SIZE, GRID_SIZE - column_offset))
        target_rows = slice(max(0, row_offset), min(GRID_SIZE, GRID_SIZE + row_offset))
        target_columns = slice(max(0, column_offset), min(GRID_SIZE, GRID_SIZE + column_offset))
        source_mask = mask[source_rows, source_columns]
        total[target_rows, target_columns] += grid[source_rows, source_columns] * source_mask
        count[target_rows, target_columns] += source_mask
    average = np.divide(total, count, out=np.zeros_like(total), where=count > 0)
    return average.ravel(), count.ravel()


def _thermal_features(packets: pd.DataFrame, scenario_id: str, cutoff_step: int) -> pd.DataFrame:
    available = available_at_checkpoint(packets, scenario_id, cutoff_step)
    required = {"cell_id", "source_id", "thermal_value", "quality_hint", "packet_id"}
    if not required.issubset(available.columns):
        raise ReconstructionError(
            f"thermal packets are missing {sorted(required - set(available.columns))}"
        )
    available = available.loc[available["event_step"].le(cutoff_step)].copy()
    valid = available.loc[
        available["thermal_value"].between(0.0, 1.0) & available["quality_hint"].between(0.0, 1.0)
    ].copy()
    columns = [
        "cell_id",
        "thermal_current",
        "thermal_peak",
        "observation_age_steps",
        "source_count",
        "mean_quality_hint",
        "mean_agreement",
        "mean_age_reliability",
        "sensor_reliability",
        "sensor_conflict",
        "observation_confidence",
        "sensor_coverage",
    ]
    if valid.empty:
        return pd.DataFrame(columns=columns)

    valid["age_steps"] = cutoff_step - valid["event_step"]
    historical_groups = valid.groupby(["cell_id", "event_step"])
    valid["historical_median"] = historical_groups["thermal_value"].transform("median")
    valid["historical_agreement"] = np.exp(
        -np.abs(valid["thermal_value"] - valid["historical_median"]) / AGREEMENT_SCALE
    )
    historical_source_count = historical_groups["source_id"].transform("nunique")
    valid["historical_diversity"] = np.where(
        historical_source_count.gt(1), 1.0, LONE_SOURCE_RELIABILITY_CAP
    )
    valid["historical_age_reliability"] = np.exp(-valid["age_steps"] / THERMAL_AGE_SCALE_STEPS)
    valid["historical_reliability"] = (
        valid["quality_hint"]
        * valid["historical_age_reliability"]
        * valid["historical_agreement"]
        * valid["historical_diversity"]
    ).clip(0.0, 1.0)
    valid["historical_weighted_value"] = valid["thermal_value"] * valid["historical_reliability"]
    valid = valid.sort_values(["cell_id", "source_id", "event_step", "available_step", "packet_id"])
    latest = valid.drop_duplicates(["cell_id", "source_id"], keep="last").copy()
    latest["cell_median"] = latest.groupby("cell_id")["thermal_value"].transform("median")
    latest["agreement"] = np.exp(
        -np.abs(latest["thermal_value"] - latest["cell_median"]) / AGREEMENT_SCALE
    )
    latest["age_reliability"] = np.exp(-latest["age_steps"] / THERMAL_AGE_SCALE_STEPS)
    source_count = latest.groupby("cell_id")["source_id"].transform("nunique")
    latest["source_diversity"] = np.where(source_count.gt(1), 1.0, LONE_SOURCE_RELIABILITY_CAP)
    latest["hint_reliability"] = latest["quality_hint"]
    latest["reliability"] = (
        latest["hint_reliability"]
        * latest["age_reliability"]
        * latest["agreement"]
        * latest["source_diversity"]
    ).clip(0.0, 1.0)
    weighted = latest["thermal_value"] * latest["reliability"]
    latest["weighted_value"] = weighted
    latest["weighted_age"] = latest["age_steps"] * latest["reliability"]

    grouped = latest.groupby("cell_id", sort=False)
    summary = grouped.agg(
        weighted_value=("weighted_value", "sum"),
        weight_sum=("reliability", "sum"),
        weighted_age=("weighted_age", "sum"),
        source_count=("source_id", "nunique"),
        mean_quality_hint=("quality_hint", "mean"),
        mean_agreement=("agreement", "mean"),
        mean_age_reliability=("age_reliability", "mean"),
        sensor_reliability=("reliability", "mean"),
        sensor_conflict=("thermal_value", lambda values: float(values.max() - values.min())),
    )
    evidence_denominator = np.maximum(summary["weight_sum"].to_numpy(dtype=float), 1.0)
    summary["thermal_current"] = np.divide(
        summary["weighted_value"],
        evidence_denominator,
        out=np.zeros(len(summary), dtype=float),
        where=evidence_denominator > 0,
    )
    summary["observation_age_steps"] = np.divide(
        summary["weighted_age"],
        summary["weight_sum"],
        out=np.full(len(summary), float(cutoff_step)),
        where=summary["weight_sum"].to_numpy() > 0,
    )
    peaks = valid.groupby("cell_id")["historical_weighted_value"].max()
    summary["thermal_peak"] = peaks
    summary["observation_confidence"] = 1.0 - np.exp(-summary["weight_sum"])
    summary["sensor_coverage"] = 1.0
    summary = summary.reset_index()
    return summary[columns]


def _weather_features(
    packets: pd.DataFrame, scenario_id: str, cutoff_step: int
) -> dict[str, float]:
    available = available_at_checkpoint(packets, scenario_id, cutoff_step)
    required = {
        "station_id",
        "packet_id",
        "wind_speed",
        "wind_from_deg",
        "temp_c",
        "humidity_pct",
    }
    if not required.issubset(available.columns):
        raise ReconstructionError(
            f"weather packets are missing {sorted(required - set(available.columns))}"
        )
    available = available.loc[available["event_step"].le(cutoff_step)].copy()
    if available.empty:
        return {
            "weather_observation_count": 0.0,
            "weather_age_steps": float(cutoff_step),
            "weather_confidence": 0.0,
            "wind_speed_ms": np.nan,
            "wind_from_sin": np.nan,
            "wind_from_cos": np.nan,
            "temperature_c": np.nan,
            "humidity_fraction": np.nan,
        }
    ordered = available.sort_values(["station_id", "event_step", "available_step", "packet_id"])
    latest = ordered.drop_duplicates("station_id", keep="last").copy()
    latest["age_steps"] = cutoff_step - latest["event_step"]
    latest["age_reliability"] = np.exp(-latest["age_steps"] / WEATHER_AGE_SCALE_STEPS)
    plausibility = pd.DataFrame(
        {
            "wind_speed": latest["wind_speed"].between(0.0, 100.0),
            "wind_direction": latest["wind_from_deg"].between(0.0, 360.0, inclusive="left"),
            "temperature": latest["temp_c"].between(-80.0, 60.0),
            "humidity": latest["humidity_pct"].between(0.0, 100.0),
        }
    )
    latest["plausibility"] = plausibility.mean(axis=1)
    latest["reliability"] = latest["age_reliability"] * latest["plausibility"]
    age_weights = latest["age_reliability"].to_numpy(dtype=float)
    confidence_weights = latest["reliability"].to_numpy(dtype=float)

    def weighted_mean(values: pd.Series, component_valid: pd.Series) -> float:
        present = values.notna().to_numpy() & component_valid.to_numpy(dtype=bool)
        valid_weights = age_weights * present
        if valid_weights.sum() == 0:
            return float("nan")
        return float(np.average(values.fillna(0).to_numpy(dtype=float), weights=valid_weights))

    angles = np.deg2rad(latest["wind_from_deg"].where(plausibility["wind_direction"]))
    any_component_valid = plausibility.any(axis=1)
    return {
        "weather_observation_count": float(len(latest)),
        "weather_age_steps": weighted_mean(latest["age_steps"], any_component_valid),
        "weather_confidence": float(1.0 - np.exp(-confidence_weights.sum() / max(len(latest), 1))),
        "wind_speed_ms": weighted_mean(latest["wind_speed"], plausibility["wind_speed"]),
        "wind_from_sin": weighted_mean(
            pd.Series(np.sin(angles), index=latest.index), plausibility["wind_direction"]
        ),
        "wind_from_cos": weighted_mean(
            pd.Series(np.cos(angles), index=latest.index), plausibility["wind_direction"]
        ),
        "temperature_c": weighted_mean(latest["temp_c"], plausibility["temperature"]),
        "humidity_fraction": weighted_mean(latest["humidity_pct"], plausibility["humidity"])
        / 100.0,
    }


def reconstruct_checkpoint(
    terrain: pd.DataFrame,
    thermal_packets: pd.DataFrame,
    weather_packets: pd.DataFrame,
    scenario_id: str,
    cutoff_step: int,
) -> pd.DataFrame:
    """Reconstruct all cells using only packets available by ``cutoff_step``.

    The returned active/cumulative probabilities are conservative evidence-derived priors for the
    later predictive phase, not claims of real-world wildfire accuracy.
    """
    if not scenario_id:
        raise ReconstructionError("scenario_id must not be empty")
    cells = _validate_terrain(terrain)
    thermal = _thermal_features(thermal_packets, scenario_id, cutoff_step)
    result = cells.merge(thermal, on="cell_id", how="left", validate="one_to_one")
    zero_columns = [
        "thermal_current",
        "thermal_peak",
        "source_count",
        "mean_quality_hint",
        "mean_agreement",
        "mean_age_reliability",
        "sensor_reliability",
        "sensor_conflict",
        "observation_confidence",
        "sensor_coverage",
    ]
    result[zero_columns] = result[zero_columns].astype("float64").fillna(0.0)
    result["observation_age_steps"] = (
        result["observation_age_steps"].astype("float64").fillna(float(cutoff_step))
    )
    observed = result["sensor_coverage"].gt(0).to_numpy()
    rock = result["land_cover"].eq("rock").to_numpy()
    result.loc[rock, ["thermal_current", "thermal_peak"]] = 0.0
    influence_observed = observed & ~rock
    current_neighbor, neighbor_count = _neighbor_average(
        result["thermal_current"].to_numpy(dtype=float), influence_observed
    )
    peak_neighbor, _ = _neighbor_average(
        result["thermal_peak"].to_numpy(dtype=float), influence_observed
    )
    active = np.where(
        observed, result["thermal_current"].to_numpy(dtype=float), current_neighbor * 0.65
    )
    affected = np.maximum(
        active,
        np.where(observed, result["thermal_peak"].to_numpy(dtype=float), peak_neighbor * 0.80),
    )
    active[rock] = 0.0
    affected[rock] = 0.0
    result["active_probability"] = np.clip(active, 0.0, 1.0)
    result["affected_probability"] = np.clip(affected, 0.0, 1.0)
    result["neighbor_observation_count"] = neighbor_count
    result["state_confidence"] = np.clip(
        result["observation_confidence"].to_numpy(dtype=float)
        + np.where(observed, 0.0, np.minimum(neighbor_count / 8.0, 1.0) * 0.35),
        0.0,
        1.0,
    )
    result["uncertainty"] = np.clip(
        1.0
        - result["state_confidence"].to_numpy(dtype=float)
        + 0.5 * result["sensor_conflict"].to_numpy(dtype=float),
        0.0,
        1.0,
    )
    weather = _weather_features(weather_packets, scenario_id, cutoff_step)
    for name, value in weather.items():
        result[name] = value
    result.insert(0, "cutoff_step", cutoff_step)
    result.insert(0, "scenario_id", scenario_id)
    return result


def load_reconstruction(project_root: Path, scenario_id: str, cutoff_step: int) -> pd.DataFrame:
    """Load processed evidence and reconstruct a scenario checkpoint."""
    processed = project_root.resolve() / "datasets" / "processed"
    paths = {
        "terrain": processed / "core_reference__terrain.parquet",
        "thermal": processed / "thermal_packets.parquet",
        "weather": processed / "weather_packets.parquet",
    }
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"run `fireline prepare` first; missing {missing}")
    return reconstruct_checkpoint(
        pd.read_parquet(paths["terrain"]),
        pd.read_parquet(paths["thermal"]),
        pd.read_parquet(paths["weather"]),
        scenario_id,
        cutoff_step,
    )
