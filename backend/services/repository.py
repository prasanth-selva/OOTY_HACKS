"""Local evidence repository with in-memory caching for expensive computations."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from fireline.evaluation import verify_project
from fireline.export_schema import describe_schema, load_submission_schema
from fireline.intelligence.blackout import load_reconstruction
from fireline.intelligence.prediction import predict_checkpoint
from fireline.intelligence.sensor_health import load_sensor_health
from fireline.intelligence.world import (
    CELL_COUNT,
    CELL_SIZE_M,
    GRID_SIZE,
    STEP_MINUTES,
    load_terrain_fields,
)

TAG_PATTERN = re.compile(r"^[a-z0-9_]{1,32}$")
REPORT_PATTERN = re.compile(r"^[A-Za-z0-9_\-]+\.md$")
TERRAIN_CODES = {"forest": 0, "shrub": 1, "grass": 2, "rock": 3}
SCENARIOS = ("CAL01", "BLIND01", "BLIND02")


def _rounded(values: np.ndarray, digits: int = 5) -> list[float]:
    return [round(float(value), digits) for value in np.asarray(values, dtype=float)]


def _ints(values: np.ndarray) -> list[int]:
    return [int(value) for value in np.asarray(values)]


class Repository:
    """Read-only access to datasets, models, and evaluation evidence."""

    def __init__(self, project_root: Path, cache_size: int = 64):
        self.root = Path(project_root).resolve()
        self.processed = self.root / "datasets" / "processed"
        self.metadata = self.root / "datasets" / "metadata" / "generated"
        self.cache_size = cache_size
        self._cache: OrderedDict[str, Any] = OrderedDict()
        self._lock = threading.RLock()
        self._tables: dict[str, pd.DataFrame] = {}

    # ------------------------------------------------------------------ caching helpers
    def _cached(self, key: str, builder: Callable[[], Any]) -> Any:
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        value = builder()
        with self._lock:
            self._cache[key] = value
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)
        return value

    def table(self, name: str) -> pd.DataFrame:
        with self._lock:
            if name not in self._tables:
                path = self.processed / f"{name}.parquet"
                if not path.is_file():
                    raise FileNotFoundError(f"processed table {name} is missing; run prepare")
                self._tables[name] = pd.read_parquet(path)
            return self._tables[name]

    def _json(self, path: Path) -> dict[str, Any]:
        if not path.is_file():
            raise FileNotFoundError(f"{path.name} is missing; run the training/benchmark workflow")
        return json.loads(path.read_text())

    # ------------------------------------------------------------------ metadata endpoints
    def health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "FIRELINE",
            "version": "1.0.0",
            "offline_first": True,
            "project_root": str(self.root),
            "timestamp": time.time(),
        }

    def terrain_payload(self) -> dict[str, Any]:
        def build() -> dict[str, Any]:
            fields = load_terrain_fields(self.root)
            return {
                "grid_size": GRID_SIZE,
                "cell_count": CELL_COUNT,
                "cell_size_m": CELL_SIZE_M,
                "step_minutes": STEP_MINUTES,
                "elevation_m": _rounded(fields.elevation_m, 2),
                "slope_deg": _rounded(fields.slope_deg, 2),
                "fuel_density": _rounded(fields.fuel_density, 4),
                "fuel_moisture": _rounded(fields.fuel_moisture, 4),
                "land_cover": _ints(
                    np.array([TERRAIN_CODES.get(str(cover), 0) for cover in fields.land_cover])
                ),
                "land_cover_codes": TERRAIN_CODES,
                "burnable": _ints(fields.burnable.astype(int)),
            }

        return self._cached("terrain", build)

    def scenarios(self) -> dict[str, Any]:
        def build() -> dict[str, Any]:
            catalog = self.table("scenario_catalog")
            checkpoints = self.table("checkpoints")
            resources = self.table("core_reference__resources")
            items = []
            for row in catalog.itertuples(index=False):
                scenario_id = str(row.scenario_id)
                subset = checkpoints.loc[checkpoints["scenario_id"].eq(scenario_id)]
                items.append(
                    {
                        "scenario_id": scenario_id,
                        "split": str(row.split),
                        "initial_step": int(row.initial_step),
                        "last_truth_step": int(row.last_truth_step),
                        "initial_ignition_cell": str(row.initial_ignition_cell),
                        "has_truth": str(row.split) == "calibration",
                        "checkpoints": sorted(int(value) for value in subset["cutoff_step"]),
                        "horizons_steps": sorted(
                            {
                                int(subset["forecast_horizon_steps_1"].iloc[0]),
                                int(subset["forecast_horizon_steps_2"].iloc[0]),
                            }
                        ),
                        "checkpoint_minutes": sorted(
                            int(value) for value in subset["cutoff_minute"]
                        ),
                    }
                )
            return {
                "scenarios": items,
                "resources": [
                    {
                        "unit_id": str(row.unit_id),
                        "start_cell": str(row.start_cell),
                        "speed_m_per_min": float(row.speed_m_per_min),
                        "capacity_cells": int(row.capacity_cells),
                        "cooldown_min": int(row.cooldown_min),
                        "status": "available",
                    }
                    for row in resources.itertuples(index=False)
                ],
                "unit_count": int(len(resources)),
            }

        return self._cached("scenarios", build)

    def scenario_checkpoints(self, scenario_id: str) -> list[int]:
        self.require_scenario(scenario_id)
        checkpoints = self.table("checkpoints")
        return sorted(
            int(value)
            for value in checkpoints.loc[
                checkpoints["scenario_id"].eq(scenario_id), "cutoff_step"
            ].tolist()
        )

    def require_scenario(self, scenario_id: str) -> None:
        if scenario_id not in SCENARIOS:
            raise KeyError(f"unknown scenario {scenario_id!r}")

    def require_checkpoint(self, scenario_id: str, cutoff_step: int) -> None:
        self.require_scenario(scenario_id)
        if cutoff_step not in self.scenario_checkpoints(scenario_id):
            raise KeyError(f"cutoff {cutoff_step} is not a supplied checkpoint for {scenario_id}")

    def dataset_report(self, name: str) -> dict[str, Any]:
        allowed = {
            "inventory": "dataset_inventory.json",
            "quality": "data_quality.json",
            "coverage": "scenario_coverage.json",
            "lineage": "lineage.json",
            "feature_dictionary": "feature_dictionary.json",
        }
        if name not in allowed:
            raise KeyError(f"unknown dataset report {name!r}")
        return self._cached(f"report:{name}", lambda: self._json(self.metadata / allowed[name]))

    def model_metadata(self) -> dict[str, Any]:
        return self._cached(
            "model_metadata",
            lambda: self._json(self.root / "models" / "blackout_logistic.metadata.json"),
        )

    def model_evaluation(self) -> dict[str, Any]:
        return self._cached(
            "model_evaluation",
            lambda: self._json(self.root / "evaluation" / "model_evaluation.json"),
        )

    def physics_fusion(self) -> dict[str, Any]:
        return self._cached(
            "physics_fusion",
            lambda: self._json(self.root / "models" / "physics_fusion.json"),
        )

    # ------------------------------------------------------------------ BLACKOUT state
    def reconstruction(self, scenario_id: str, cutoff_step: int) -> pd.DataFrame:
        self.require_checkpoint(scenario_id, cutoff_step)

        def build() -> pd.DataFrame:
            return load_reconstruction(self.root, scenario_id, cutoff_step)

        return self._cached(f"recon:{scenario_id}:{cutoff_step}", build)

    def sensor_health(self, scenario_id: str, cutoff_step: int) -> dict[str, Any]:
        self.require_checkpoint(scenario_id, cutoff_step)
        return self._cached(
            f"sensor:{scenario_id}:{cutoff_step}",
            lambda: load_sensor_health(self.root, scenario_id, cutoff_step),
        )

    def blackout_payload(self, scenario_id: str, cutoff_step: int) -> dict[str, Any]:
        self.require_checkpoint(scenario_id, cutoff_step)

        def build() -> dict[str, Any]:
            frame = self.reconstruction(scenario_id, cutoff_step)
            health = self.sensor_health(scenario_id, cutoff_step)
            weather = {
                "wind_speed_ms": float(frame["wind_speed_ms"].iloc[0]),
                "wind_from_sin": float(frame["wind_from_sin"].iloc[0]),
                "wind_from_cos": float(frame["wind_from_cos"].iloc[0]),
                "temperature_c": float(frame["temperature_c"].iloc[0]),
                "humidity_fraction": float(frame["humidity_fraction"].iloc[0]),
                "weather_observation_count": float(frame["weather_observation_count"].iloc[0]),
                "weather_age_steps": float(frame["weather_age_steps"].iloc[0]),
                "weather_confidence": float(frame["weather_confidence"].iloc[0]),
            }
            if all(np.isfinite(weather[key]) for key in ("wind_from_sin", "wind_from_cos")):
                weather["wind_from_deg"] = float(
                    np.degrees(np.arctan2(weather["wind_from_sin"], weather["wind_from_cos"]))
                    % 360.0
                )
            else:
                weather["wind_from_deg"] = None
            observed = frame["sensor_coverage"].gt(0)
            conflicting = frame["sensor_conflict"].gt(0.5)
            blackout_mask = ~observed
            active = frame["active_probability"].to_numpy(dtype=float)
            affected = frame["affected_probability"].to_numpy(dtype=float)
            return {
                "scenario_id": scenario_id,
                "cutoff_step": cutoff_step,
                "cutoff_minute": cutoff_step * STEP_MINUTES,
                "grid_size": GRID_SIZE,
                "cell_count": CELL_COUNT,
                "weather": weather,
                "summary": {
                    "observed_cells": int(observed.sum()),
                    "blackout_cells": int(blackout_mask.sum()),
                    "blackout_fraction": float(blackout_mask.mean()),
                    "conflict_cells": int(conflicting.sum()),
                    "active_mass": float(active.sum()),
                    "affected_mass": float(affected.sum()),
                    "active_cells_above_half": int((active >= 0.5).sum()),
                    "affected_cells_above_half": int((affected >= 0.5).sum()),
                    "mean_uncertainty": float(frame["uncertainty"].mean()),
                    "mean_observation_confidence": float(frame["observation_confidence"].mean()),
                    "mean_sensor_reliability": float(frame["sensor_reliability"].mean()),
                    "stale_cells": int(health["overall"]["stale_cells"]),
                },
                "sensor_health": health,
                "cells": {
                    "active_probability": _rounded(active),
                    "affected_probability": _rounded(affected),
                    "observation_confidence": _rounded(frame["observation_confidence"]),
                    "state_confidence": _rounded(frame["state_confidence"]),
                    "uncertainty": _rounded(frame["uncertainty"]),
                    "sensor_coverage": _ints(frame["sensor_coverage"]),
                    "sensor_reliability": _rounded(frame["sensor_reliability"]),
                    "sensor_conflict": _rounded(frame["sensor_conflict"]),
                    "thermal_current": _rounded(frame["thermal_current"]),
                    "thermal_peak": _rounded(frame["thermal_peak"]),
                    "source_count": _ints(frame["source_count"]),
                    "observation_age_steps": _rounded(frame["observation_age_steps"], 2),
                    "neighbor_observation_count": _rounded(frame["neighbor_observation_count"], 3),
                    "blackout_mask": _ints(blackout_mask.astype(int)),
                    "conflict_mask": _ints(conflicting.astype(int)),
                },
            }

        return self._cached(f"blackout:{scenario_id}:{cutoff_step}", build)

    # ------------------------------------------------------------------ forecasts
    def forecast_payload(self, scenario_id: str, cutoff_step: int) -> dict[str, Any]:
        self.require_checkpoint(scenario_id, cutoff_step)

        def build() -> dict[str, Any]:
            frame = predict_checkpoint(self.root, scenario_id, cutoff_step)
            reconstruction = self.reconstruction(scenario_id, cutoff_step)
            metadata = self.model_metadata()
            if len(frame) != len(reconstruction):
                raise ValueError("forecast and reconstruction row counts differ")
            active = frame["probability_active_burning"].to_numpy(dtype=float)
            affected = frame["probability_cumulative_affected"].to_numpy(dtype=float)
            new_30 = frame["probability_new_affected_30m"].to_numpy(dtype=float)
            new_60 = frame["probability_new_affected_60m"].to_numpy(dtype=float)
            cells = {
                "probability_active_burning": _rounded(active),
                "probability_cumulative_affected": _rounded(affected),
                "probability_new_affected_30m": _rounded(new_30),
                "probability_new_affected_60m": _rounded(new_60),
                "reconstruction_active": _rounded(frame["reconstruction_active"]),
                "reconstruction_affected": _rounded(frame["reconstruction_affected"]),
                "uncertainty": _rounded(reconstruction["uncertainty"]),
                "observation_confidence": _rounded(reconstruction["observation_confidence"]),
                "thermal_current": _rounded(reconstruction["thermal_current"]),
                "thermal_peak": _rounded(reconstruction["thermal_peak"]),
                "observation_age_steps": _rounded(reconstruction["observation_age_steps"], 2),
                "source_count": _ints(reconstruction["source_count"]),
                "sensor_reliability": _rounded(reconstruction["sensor_reliability"]),
                "sensor_conflict": _rounded(reconstruction["sensor_conflict"]),
                "state_confidence": _rounded(reconstruction["state_confidence"]),
            }
            for optional in (
                "physics_calibrated_new_30m",
                "physics_calibrated_new_60m",
                "physics_raw_new_30m",
                "physics_raw_new_60m",
            ):
                if optional in frame.columns:
                    cells[optional] = _rounded(frame[optional])
            top_indices = np.argsort(new_60)[::-1][:10]
            fusion_holdout = metadata.get("physics_fusion", {}).get("holdout", {})
            return {
                "scenario_id": scenario_id,
                "cutoff_step": cutoff_step,
                "cutoff_minute": cutoff_step * STEP_MINUTES,
                "in_sample_calibration_scenario": scenario_id == "CAL01",
                "cells": cells,
                "summary": {
                    "mean_active_burning": float(active.mean()),
                    "mean_cumulative_affected": float(affected.mean()),
                    "mean_new_affected_30m": float(new_30.mean()),
                    "mean_new_affected_60m": float(new_60.mean()),
                    "cells_active_above_half": int((active >= 0.5).sum()),
                    "cells_affected_above_half": int((affected >= 0.5).sum()),
                    "cells_new_60m_above_10pct": int((new_60 >= 0.10).sum()),
                    "cells_new_60m_above_20pct": int((new_60 >= 0.20).sum()),
                    "top_risk_cells": [
                        {
                            "cell_index": int(index),
                            "cell_id": f"C{int(index):04d}",
                            "probability_new_affected_60m": round(float(new_60[index]), 5),
                            "probability_new_affected_30m": round(float(new_30[index]), 5),
                            "probability_cumulative_affected": round(float(affected[index]), 5),
                        }
                        for index in top_indices
                    ],
                },
                "model": {
                    "model_version": metadata.get("model_version"),
                    "selected_predictors": metadata.get("selected_predictors"),
                    "fusion_weights": metadata.get("physics_fusion", {}).get("fusion_weights"),
                    "feature_schema": metadata.get("feature_schema"),
                    "feature_importance": metadata.get("feature_importance"),
                    "authorized_training_scenarios": metadata.get("authorized_training_scenarios"),
                    "fusion_holdout": {
                        target: {
                            "brier_ml": values["ml_selected"]["brier_score"],
                            "brier_fused": values["fused_selected"]["brier_score"],
                            "brier_physics_calibrated": values["physics_calibrated"]["brier_score"],
                            "pr_auc_fused": values["fused_selected"]["pr_auc"],
                            "roc_auc_fused": values["fused_selected"]["roc_auc"],
                            "physics_weight": values["fusion_weight_on_physics"],
                        }
                        for target, values in fusion_holdout.items()
                    },
                    "note": "Synthetic benchmark only. CAL01 is the calibration scenario; "
                    "checkpoint-66 holdout metrics are reported separately.",
                },
            }

        return self._cached(f"forecast:{scenario_id}:{cutoff_step}", build)

    # ------------------------------------------------------------------ evaluation & benchmarks
    def benchmark_report(self, tag: str = "nominal") -> dict[str, Any]:
        if not TAG_PATTERN.match(tag):
            raise KeyError("invalid benchmark tag")
        path = self.root / "evaluation" / f"strategy_benchmark_{tag}.json"
        if not path.is_file():
            path = self.root / "outputs" / "benchmarks" / f"benchmark_{tag}.json"
        return self._cached(f"benchmark:{tag}", lambda: self._json(path))

    def benchmark_tags(self) -> list[str]:
        tags: set[str] = set()
        for directory, pattern in (
            (self.root / "evaluation", "strategy_benchmark_*.json"),
            (self.root / "outputs" / "benchmarks", "benchmark_*.json"),
        ):
            if directory.is_dir():
                for path in directory.glob(pattern):
                    tag = path.stem.split("strategy_benchmark_")[-1].split("benchmark_")[-1]
                    if tag and not tag.startswith("candidate_") and TAG_PATTERN.match(tag):
                        tags.add(tag)
        return sorted(tags)

    def verification(self) -> dict[str, Any]:
        return self._cached("verification", lambda: verify_project(self.root))

    def evaluation_center(self) -> dict[str, Any]:
        def build() -> dict[str, Any]:
            verification = self.verification()
            model = self.model_evaluation()
            metadata = self.model_metadata()
            benchmarks = {}
            for tag in self.benchmark_tags():
                try:
                    benchmarks[tag] = self.benchmark_report(tag)
                except FileNotFoundError:
                    continue
            submission_path = self.root / "outputs" / "submission" / "MANIFEST.json"
            submission = (
                json.loads(submission_path.read_text()) if submission_path.is_file() else None
            )
            export_path = self.root / "outputs" / "blind_predictions_provisional.csv"
            export_info = {
                "exists": export_path.is_file(),
                "bytes": export_path.stat().st_size if export_path.is_file() else 0,
                "sidecar_exists": export_path.with_suffix(".csv.sha256").is_file(),
            }
            return {
                "verification": verification,
                "model_validation": {
                    "protocol": model.get("protocol"),
                    "before_after_checkpoint_66": model.get("before_after_checkpoint_66"),
                    "targets": {
                        target: {
                            "selected_predictor": values.get("selected_predictor"),
                            "selected_threshold": values.get("selected_threshold"),
                            "selection_rule": values.get("selection_rule"),
                            "development": values.get("development"),
                            "inspected_checkpoint_66": values.get("inspected_checkpoint_66"),
                        }
                        for target, values in model.get("targets", {}).items()
                    },
                    "physics_fusion": model.get("physics_fusion"),
                },
                "model_metadata": {
                    "model_version": metadata.get("model_version"),
                    "model_sha256": metadata.get("model_sha256"),
                    "random_seed": metadata.get("random_seed"),
                    "dataset_archive_sha256": metadata.get("dataset_archive_sha256"),
                    "authorized_training_scenarios": metadata.get("authorized_training_scenarios"),
                    "limitations": metadata.get("limitations"),
                },
                "benchmarks": {
                    tag: {
                        "cutoff_step": report.get("cutoff_step"),
                        "horizon_steps": report.get("horizon_steps"),
                        "seeds": report.get("seeds"),
                        "wind_shift": report.get("wind_shift"),
                        "by_strategy": report.get("by_strategy"),
                        "comparisons_vs_no_intervention": report.get(
                            "comparisons_vs_no_intervention"
                        ),
                        "total_elapsed_seconds": report.get("total_elapsed_seconds"),
                        "notes": report.get("notes"),
                    }
                    for tag, report in benchmarks.items()
                },
                "blind_export": export_info,
                "submission": submission,
                "adaption": self.adaption_status(),
            }

        return self._cached("evaluation_center", build)

    def adaption_status(self) -> dict[str, Any]:
        from importlib.util import find_spec

        evidence_dir = self.root / "experiments" / "adaption"
        runs: list[dict[str, Any]] = []
        if evidence_dir.is_dir():
            for manifest in sorted(evidence_dir.glob("*/manifest.json")):
                try:
                    runs.append(json.loads(manifest.read_text()))
                except json.JSONDecodeError:
                    continue
        completed = [run for run in runs if run.get("status") == "completed"]
        return {
            "status": "completed" if completed else "blocked",
            "api_key_configured": bool(os.environ.get("ADAPTION_API_KEY")),
            "sdk_installed": find_spec("adaption") is not None,
            "recorded_experiments": len(runs),
            "completed_experiments": len(completed),
            "runs": runs,
            "reason": None
            if completed
            else "Owner authentication (ADAPTION_API_KEY) and a verified Adaption AI "
            "experiment are required. No Adaption dataset, run, model, or metric is claimed.",
            "document": "docs/ADAPTION_AI_INTEGRATION.md",
            "offline_core_unaffected": True,
        }

    def submission_schema(self) -> dict[str, Any]:
        return describe_schema(load_submission_schema(self.root))

    def reports_list(self) -> list[dict[str, Any]]:
        docs = self.root / "docs"
        items = []
        if docs.is_dir():
            for path in sorted(docs.glob("*.md")):
                title = path.stem.replace("_", " ").title()
                for line in path.read_text(errors="replace").splitlines():
                    if line.startswith("# "):
                        title = line[2:].strip()
                        break
                items.append({"filename": path.name, "title": title, "bytes": path.stat().st_size})
        return items

    def report(self, filename: str) -> dict[str, Any]:
        if not REPORT_PATTERN.match(filename):
            raise KeyError("invalid report name")
        path = (self.root / "docs" / filename).resolve()
        docs = (self.root / "docs").resolve()
        if not path.is_relative_to(docs) or not path.is_file():
            raise KeyError("report not found")
        return {"filename": filename, "markdown": path.read_text(errors="replace")}

    # ------------------------------------------------------------------ mission overview
    def overview(self, scenario_id: str, cutoff_step: int) -> dict[str, Any]:
        self.require_checkpoint(scenario_id, cutoff_step)

        def build() -> dict[str, Any]:
            blackout = self.blackout_payload(scenario_id, cutoff_step)
            forecast = self.forecast_payload(scenario_id, cutoff_step)
            scenarios = self.scenarios()
            scenario = next(
                item for item in scenarios["scenarios"] if item["scenario_id"] == scenario_id
            )
            health = blackout["sensor_health"]
            weather = blackout["weather"]
            forecast_summary = forecast["summary"]
            recon_summary = blackout["summary"]
            alerts: list[dict[str, str]] = []
            if recon_summary["blackout_fraction"] > 0.15:
                share = recon_summary["blackout_fraction"] * 100.0
                alerts.append(
                    {
                        "severity": "warning",
                        "title": "Sensor coverage gap",
                        "detail": (
                            f"{recon_summary['blackout_cells']} cells ({share:.1f}%) "
                            f"have no observation by step {cutoff_step}."
                        ),
                    }
                )
            if recon_summary["conflict_cells"] > 0:
                alerts.append(
                    {
                        "severity": "warning",
                        "title": "Conflicting thermal readings",
                        "detail": (
                            f"{recon_summary['conflict_cells']} observed cells have source "
                            "spread above the conflict threshold."
                        ),
                    }
                )
            if health["overall"]["delayed_packets"] > 0:
                median_delay = health["overall"]["median_delay_steps"]
                alerts.append(
                    {
                        "severity": "info",
                        "title": "Delayed packet arrivals",
                        "detail": (
                            f"{health['overall']['delayed_packets']} available packets arrived "
                            f"after measurement (median delay {median_delay:.0f} steps)."
                        ),
                    }
                )
            if forecast_summary["cells_new_60m_above_20pct"] > 0:
                high_risk = forecast_summary["cells_new_60m_above_20pct"]
                alerts.append(
                    {
                        "severity": "critical",
                        "title": "High 60-minute spread risk",
                        "detail": (
                            f"{high_risk} currently unaffected cells exceed 20% probability "
                            "of new spread within 60 minutes."
                        ),
                    }
                )
            wind_speed = weather.get("wind_speed_ms")
            if wind_speed is not None and np.isfinite(wind_speed) and wind_speed >= 9.0:
                wind_from = weather.get("wind_from_deg") or 0.0
                alerts.append(
                    {
                        "severity": "warning",
                        "title": "Strong winds",
                        "detail": (
                            f"Reconstructed wind speed is {wind_speed:.1f} m/s "
                            f"from {wind_from:.0f} degrees."
                        ),
                    }
                )
            if recon_summary["mean_uncertainty"] > 0.6:
                alerts.append(
                    {
                        "severity": "info",
                        "title": "Elevated state uncertainty",
                        "detail": (
                            f"Mean per-cell uncertainty is {recon_summary['mean_uncertainty']:.2f}."
                        ),
                    }
                )
            return {
                "scenario": scenario,
                "cutoff_step": cutoff_step,
                "cutoff_minute": cutoff_step * STEP_MINUTES,
                "weather": weather,
                "reconstruction": recon_summary,
                "forecast": forecast_summary,
                "sensor": {
                    "overall": health["overall"],
                    "sources": health["sources"],
                    "weather": health["weather"],
                },
                "resources": scenarios["resources"],
                "resource_summary": {
                    "unit_count": scenarios["unit_count"],
                    "total_capacity_cells": int(
                        sum(unit["capacity_cells"] for unit in scenarios["resources"])
                    ),
                    "available_units": sum(
                        1 for unit in scenarios["resources"] if unit["status"] == "available"
                    ),
                },
                "alerts": alerts,
                "model": forecast["model"],
            }

        return self._cached(f"overview:{scenario_id}:{cutoff_step}", build)
