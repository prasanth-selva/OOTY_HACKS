"""Availability-safe sensor network health analysis for THE BLACKOUT."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from fireline.data.pipeline import available_at_checkpoint

AGREEMENT_SCALE = 0.25
AGE_SCALE_STEPS = 12.0
LONE_SOURCE_CAP = 0.60
STALE_AFTER_STEPS = 6


def _out_of_order_count(frame: pd.DataFrame) -> int:
    """Count packets that arrived before a packet measured earlier by the same source."""
    count = 0
    for _, group in frame.sort_values(["source_id", "event_step", "packet_id"]).groupby(
        "source_id"
    ):
        arrival = group["available_step"].to_numpy(dtype=int)
        if len(arrival) > 1:
            count += int((arrival[:-1] > arrival[1:]).sum())
    return count


def sensor_health(
    terrain: pd.DataFrame,
    thermal_packets: pd.DataFrame,
    weather_packets: pd.DataFrame,
    scenario_id: str,
    cutoff_step: int,
) -> dict[str, Any]:
    """Analyse sensor reliability, coverage gaps, conflicts, and delays at one checkpoint."""
    thermal = available_at_checkpoint(thermal_packets, scenario_id, cutoff_step)
    thermal = thermal.loc[thermal["event_step"].le(cutoff_step)].copy()
    weather = available_at_checkpoint(weather_packets, scenario_id, cutoff_step)
    weather = weather.loc[weather["event_step"].le(cutoff_step)].copy()

    valid = thermal.loc[
        thermal["thermal_value"].between(0.0, 1.0) & thermal["quality_hint"].between(0.0, 1.0)
    ].copy()
    valid["age_steps"] = cutoff_step - valid["event_step"]
    if valid.empty:
        source_rows: list[dict[str, Any]] = []
        overall: dict[str, Any] = {
            "available_packets": 0,
            "delayed_packets": 0,
            "out_of_order_packets": 0,
            "conflict_cells": 0,
            "observed_cells": 0,
            "stale_cells": 0,
            "blackout_cells": len(terrain),
            "median_delay_steps": 0.0,
            "max_delay_steps": 0,
            "mean_quality_hint": 0.0,
            "mean_reliability": 0.0,
        }
    else:
        group = valid.groupby(["cell_id", "event_step"])
        valid["step_median"] = group["thermal_value"].transform("median")
        valid["agreement"] = np.exp(
            -np.abs(valid["thermal_value"] - valid["step_median"]) / AGREEMENT_SCALE
        )
        valid["diversity"] = np.where(
            group["source_id"].transform("nunique").gt(1), 1.0, LONE_SOURCE_CAP
        )
        valid["age_reliability"] = np.exp(-valid["age_steps"] / AGE_SCALE_STEPS)
        valid["reliability"] = (
            valid["quality_hint"]
            * valid["agreement"]
            * valid["diversity"]
            * valid["age_reliability"]
        ).clip(0.0, 1.0)
        valid["delay_steps"] = valid["available_step"] - valid["event_step"]

        source_rows = []
        for source_id, group_frame in valid.groupby("source_id"):
            source_rows.append(
                {
                    "source_id": str(source_id),
                    "packets_available": int(len(group_frame)),
                    "cells_covered": int(group_frame["cell_id"].nunique()),
                    "delayed_packets": int(group_frame["delay_steps"].gt(0).sum()),
                    "mean_delay_steps": round(float(group_frame["delay_steps"].mean()), 3),
                    "max_delay_steps": int(group_frame["delay_steps"].max()),
                    "mean_age_steps": round(float(group_frame["age_steps"].mean()), 3),
                    "mean_quality_hint": round(float(group_frame["quality_hint"].mean()), 4),
                    "mean_agreement": round(float(group_frame["agreement"].mean()), 4),
                    "mean_reliability": round(float(group_frame["reliability"].mean()), 4),
                    "share_of_packets": round(len(group_frame) / len(valid), 4),
                }
            )
        source_rows.sort(key=lambda row: (-row["mean_reliability"], row["source_id"]))

        latest_age = valid.groupby("cell_id")["age_steps"].min()
        observed_cells = int(valid["cell_id"].nunique())
        stale_cells = int(latest_age.gt(STALE_AFTER_STEPS).sum())
        conflict_per_cell = valid.groupby("cell_id")["thermal_value"].agg(
            lambda values: float(values.max() - values.min())
        )
        conflict_cells = int(conflict_per_cell.gt(AGREEMENT_SCALE * 2).sum())
        delays = valid["delay_steps"]
        overall = {
            "available_packets": int(len(valid)),
            "delayed_packets": int(delays.gt(0).sum()),
            "out_of_order_packets": _out_of_order_count(valid),
            "conflict_cells": conflict_cells,
            "observed_cells": observed_cells,
            "stale_cells": stale_cells,
            "blackout_cells": int(len(terrain) - observed_cells),
            "median_delay_steps": float(delays.median()),
            "max_delay_steps": int(delays.max()),
            "mean_quality_hint": round(float(valid["quality_hint"].mean()), 4),
            "mean_reliability": round(float(valid["reliability"].mean()), 4),
        }

    weather_summary: dict[str, Any] = {
        "available_packets": int(len(weather)),
        "stations_reporting": int(weather["station_id"].nunique()) if len(weather) else 0,
        "delayed_packets": int((weather["available_step"] > weather["event_step"]).sum())
        if len(weather)
        else 0,
        "max_delay_steps": int((weather["available_step"] - weather["event_step"]).max())
        if len(weather)
        else 0,
        "missing_components": {
            column: int(weather[column].isna().sum())
            for column in ("wind_speed", "wind_from_deg", "temp_c", "humidity_pct")
        }
        if len(weather)
        else {},
    }
    return {
        "scenario_id": scenario_id,
        "cutoff_step": cutoff_step,
        "overall": overall,
        "sources": source_rows,
        "weather": weather_summary,
    }


def load_sensor_health(project_root: Path, scenario_id: str, cutoff_step: int) -> dict[str, Any]:
    processed = Path(project_root).resolve() / "datasets" / "processed"
    return sensor_health(
        pd.read_parquet(processed / "core_reference__terrain.parquet"),
        pd.read_parquet(processed / "thermal_packets.parquet"),
        pd.read_parquet(processed / "weather_packets.parquet"),
        scenario_id,
        cutoff_step,
    )
