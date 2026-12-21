"""Physics-ensemble forecasting and validated physics-ML fusion for BLACKOUT targets.

Protocol (all on CAL01 only):
1. Physics transition kernel is fitted from the supplied historical transitions.
2. Monte Carlo physics forecasts are produced at CAL01 checkpoints from availability-safe
   reconstructions.
3. A one-dimensional logistic recalibrator per new-spread horizon is fitted on the earlier
   checkpoints; the fusion weight against the ML/reconstruction prior is selected on a validation
   checkpoint; the recalibrator is then refitted on all non-holdout checkpoints.
4. The final checkpoint is reported as a held-out evaluation.

BLIND01/BLIND02 truth is never available and never used for fitting or weighting.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    log_loss,
    precision_score,
    recall_score,
    roc_auc_score,
)

from fireline.intelligence.blackout import load_reconstruction
from fireline.intelligence.prediction import _ece, _metrics
from fireline.intelligence.simulation import (
    FireSimulator,
    SimConfig,
    TransitionCalibration,
    fit_transition_calibration,
)
from fireline.intelligence.world import (
    CELL_COUNT,
    TerrainFields,
    load_terrain_fields,
    packet_weather_series,
)

HORIZONTAL_TARGETS = ("new_affected_3", "new_affected_6")
FUSION_WEIGHT_GRID = (0.0, 0.25, 0.5, 0.75, 1.0)
VALIDATION_CUTOFF = 54
HOLDOUT_CUTOFF = 66
FIT_CUTOFFS = (18, 30, 42, 54)


class ForecastError(ValueError):
    """Raised when physics forecasts or fusion artifacts are invalid."""


@dataclass(frozen=True)
class PhysicsForecastConfig:
    members: int = 24
    seed: int = 777
    horizon_steps: int = 6
    burn_duration_steps: int = 6
    spread_bias: float = 0.0
    environment_weight: float = 1.0


DEFAULT_PHYSICS_CONFIG = PhysicsForecastConfig()


def _logit(probabilities: np.ndarray, epsilon: float = 1e-4) -> np.ndarray:
    clipped = np.clip(np.asarray(probabilities, dtype=float), epsilon, 1.0 - epsilon)
    return np.log(clipped / (1.0 - clipped))


def fit_recalibrator(probabilities: np.ndarray, labels: np.ndarray) -> dict[str, float]:
    """Fit p_cal = sigmoid(a * logit(p_physics) + b) on authorised CAL01 labels."""
    features = _logit(probabilities)[:, None]
    model = LogisticRegression(C=1e6, max_iter=500, random_state=2026)
    model.fit(features, np.asarray(labels, dtype=int))
    return {"slope": float(model.coef_[0][0]), "intercept": float(model.intercept_[0])}


def apply_recalibrator(probabilities: np.ndarray, calibrator: dict[str, float]) -> np.ndarray:
    logits = _logit(probabilities)
    combined = calibrator["slope"] * logits + calibrator["intercept"]
    return 1.0 / (1.0 + np.exp(-combined))


def physics_forecast_for_checkpoint(
    project_root: Path,
    scenario_id: str,
    cutoff_step: int,
    fields: TerrainFields | None = None,
    calibration: TransitionCalibration | None = None,
    config: PhysicsForecastConfig = DEFAULT_PHYSICS_CONFIG,
    reconstruction: pd.DataFrame | None = None,
) -> dict[str, np.ndarray]:
    """Run a seeded Monte Carlo physics forecast from availability-safe reconstruction."""
    root = Path(project_root).resolve()
    fields = fields or load_terrain_fields(root)
    calibration = calibration or fit_transition_calibration(root)
    reconstruction = (
        reconstruction
        if reconstruction is not None
        else load_reconstruction(root, scenario_id, cutoff_step)
    )
    series = packet_weather_series(root, scenario_id, cutoff_step, config.horizon_steps)
    simulator = FireSimulator(
        fields,
        calibration,
        SimConfig(
            burn_duration_steps=config.burn_duration_steps,
            spread_bias=config.spread_bias,
            environment_weight=config.environment_weight,
            seed=config.seed,
        ),
    )
    return simulator.forecast_probabilities(
        reconstruction["active_probability"].to_numpy(dtype=float),
        reconstruction["affected_probability"].to_numpy(dtype=float),
        series,
        members=config.members,
        seed=config.seed,
        horizon_steps=config.horizon_steps,
    )


def _target_probabilities(
    physics: dict[str, np.ndarray],
    calibrators: dict[str, dict[str, float]],
) -> dict[str, np.ndarray]:
    return {
        "new_30m": apply_recalibrator(physics["new_30m"], calibrators["new_30m"]),
        "new_60m": apply_recalibrator(physics["new_60m"], calibrators["new_60m"]),
    }


def _probability_metrics(
    truth: pd.Series, probabilities: np.ndarray, threshold: float = 0.5
) -> dict[str, Any]:
    metrics = _metrics(truth, probabilities)
    predicted = probabilities >= threshold
    metrics["precision"] = float(precision_score(truth, predicted, zero_division=0))
    metrics["recall"] = float(recall_score(truth, predicted, zero_division=0))
    metrics["f1"] = float(f1_score(truth, predicted, zero_division=0))
    metrics["brier_score"] = float(brier_score_loss(truth, np.clip(probabilities, 0.0, 1.0)))
    metrics["log_loss"] = float(
        log_loss(truth, np.clip(probabilities, 1e-6, 1 - 1e-6), labels=[0, 1])
    )
    metrics["pr_auc"] = float(average_precision_score(truth, probabilities))
    metrics["roc_auc"] = (
        float(roc_auc_score(truth, probabilities)) if len(np.unique(truth)) == 2 else None
    )
    metrics["ece_10_bin"] = float(_ece(truth, np.clip(probabilities, 0.0, 1.0)))
    return metrics


def calibrate_physics_fusion(
    project_root: Path,
    config: PhysicsForecastConfig = DEFAULT_PHYSICS_CONFIG,
    write_artifact: bool = True,
) -> dict[str, Any]:
    """Fit calibration and fusion weights on CAL01 and evaluate the held-out checkpoint."""
    start = time.perf_counter()
    root = Path(project_root).resolve()
    fields = load_terrain_fields(root)
    calibration = fit_transition_calibration(root)
    truth = pd.read_parquet(root / "datasets" / "processed" / "calibration_truth.parquet")
    truth = truth.loc[truth["scenario_id"].eq("CAL01")]
    cutoffs = (18, 30, 42, 54, 66)
    physics_by_cutoff: dict[int, dict[str, np.ndarray]] = {}
    truth_by_cutoff: dict[int, pd.DataFrame] = {}
    reconstruction_by_cutoff: dict[int, pd.DataFrame] = {}
    for cutoff in cutoffs:
        reconstruction = load_reconstruction(root, "CAL01", cutoff).sort_values("cell_id")
        physics_by_cutoff[cutoff] = physics_forecast_for_checkpoint(
            root,
            "CAL01",
            cutoff,
            fields=fields,
            calibration=calibration,
            config=config,
            reconstruction=reconstruction,
        )
        truth_by_cutoff[cutoff] = (
            truth.loc[truth["cutoff_step"].eq(cutoff)].sort_values("cell_id").reset_index(drop=True)
        )
        reconstruction_by_cutoff[cutoff] = reconstruction.reset_index(drop=True)

    # Stage A calibrator uses cutoffs 18, 30, 42; fusion weight is selected at cutoff 54.
    calibrators_a: dict[str, dict[str, float]] = {}
    for key, target in (("new_30m", "new_affected_3"), ("new_60m", "new_affected_6")):
        probabilities = np.concatenate([physics_by_cutoff[c][key] for c in (18, 30, 42)])
        labels = np.concatenate(
            [truth_by_cutoff[c][target].to_numpy(dtype=int) for c in (18, 30, 42)]
        )
        calibrators_a[key] = fit_recalibrator(probabilities, labels)

    selection: dict[str, Any] = {}
    for key, target_name, base_column in (
        ("new_30m", "new_affected_3", "active_probability"),
        ("new_60m", "new_affected_6", "affected_probability"),
    ):
        calibrated = apply_recalibrator(
            physics_by_cutoff[VALIDATION_CUTOFF][key], calibrators_a[key]
        )
        baseline = reconstruction_by_cutoff[VALIDATION_CUTOFF][base_column].to_numpy(dtype=float)
        labels = truth_by_cutoff[VALIDATION_CUTOFF][target_name]
        grid: list[dict[str, float]] = []
        best_weight = 0.0
        best_brier = float("inf")
        for weight in FUSION_WEIGHT_GRID:
            fused = weight * calibrated + (1.0 - weight) * baseline
            brier = float(brier_score_loss(labels, np.clip(fused, 0.0, 1.0)))
            grid.append({"weight": weight, "brier_score": brier})
            if brier < best_brier:
                best_brier = brier
                best_weight = weight
        selection[key] = {
            "validation_cutoff": VALIDATION_CUTOFF,
            "selected_weight_on_physics": best_weight,
            "brier_by_weight": grid,
            "baseline_column": base_column,
            "calibrated_physics_brier": float(brier_score_loss(labels, calibrated)),
            "baseline_brier": float(brier_score_loss(labels, baseline)),
        }

    # Stage B: refit calibrators on all non-holdout calibration checkpoints.
    calibrators: dict[str, dict[str, float]] = {}
    for key, target in (("new_30m", "new_affected_3"), ("new_60m", "new_affected_6")):
        probabilities = np.concatenate([physics_by_cutoff[c][key] for c in FIT_CUTOFFS])
        labels = np.concatenate(
            [truth_by_cutoff[c][target].to_numpy(dtype=int) for c in FIT_CUTOFFS]
        )
        calibrators[key] = fit_recalibrator(probabilities, labels)

    holdout: dict[str, Any] = {}
    for key, target, base_column in (
        ("new_30m", "new_affected_3", "active_probability"),
        ("new_60m", "new_affected_6", "affected_probability"),
    ):
        calibrated = apply_recalibrator(physics_by_cutoff[HOLDOUT_CUTOFF][key], calibrators[key])
        baseline = reconstruction_by_cutoff[HOLDOUT_CUTOFF][base_column].to_numpy(dtype=float)
        weight = selection[key]["selected_weight_on_physics"]
        fused = weight * calibrated + (1.0 - weight) * baseline
        labels = truth_by_cutoff[HOLDOUT_CUTOFF][target]
        holdout[target] = {
            "holdout_cutoff": HOLDOUT_CUTOFF,
            "fusion_weight_on_physics": weight,
            "reconstruction_baseline": _probability_metrics(labels, baseline),
            "physics_raw": _probability_metrics(labels, physics_by_cutoff[HOLDOUT_CUTOFF][key]),
            "physics_calibrated": _probability_metrics(labels, calibrated),
            "fused_selected": _probability_metrics(labels, fused),
            "brier_improvement_vs_baseline_pct": float(
                (brier_score_loss(labels, baseline) - brier_score_loss(labels, fused))
                / brier_score_loss(labels, baseline)
                * 100.0
            ),
        }

    archive_hash = hashlib.sha256(
        (root / "PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip").read_bytes()
        if (root / "PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip").is_file()
        else b""
    ).hexdigest()
    artifact: dict[str, Any] = {
        "artifact_version": "physics-fusion-v1",
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "authorized_scenarios": ["CAL01"],
        "archive_sha256": archive_hash,
        "physics_config": asdict(config),
        "transition_kernel": asdict(calibration),
        "training_cutoffs": list(FIT_CUTOFFS),
        "validation_cutoff": VALIDATION_CUTOFF,
        "holdout_cutoff": HOLDOUT_CUTOFF,
        "calibrator_selection": calibrators_a,
        "calibrators": calibrators,
        "fusion_weights": {
            "new_30m": selection["new_30m"]["selected_weight_on_physics"],
            "new_60m": selection["new_60m"]["selected_weight_on_physics"],
        },
        "weight_selection": selection,
        "holdout": holdout,
        "elapsed_seconds": time.perf_counter() - start,
        "notes": [
            "Synthetic benchmark only; BLIND01/BLIND02 outcomes were never used.",
            "Physics kernel is fitted from supplied historical transitions; calibration uses "
            "CAL01 labels only.",
            "Active-burning and cumulative-affected targets keep the validation-selected "
            "logistic/reconstruction predictors; fusion applies to new-spread horizons.",
        ],
    }
    if write_artifact:
        model_dir = root / "models"
        model_dir.mkdir(parents=True, exist_ok=True)
        (model_dir / "physics_fusion.json").write_text(
            json.dumps(artifact, indent=2, sort_keys=True) + "\n"
        )
    return artifact


def load_physics_fusion(project_root: Path) -> dict[str, Any] | None:
    path = Path(project_root).resolve() / "models" / "physics_fusion.json"
    if not path.is_file():
        return None
    artifact = json.loads(path.read_text())
    if artifact.get("authorized_scenarios") != ["CAL01"]:
        raise ForecastError("physics fusion artifact has invalid provenance")
    return artifact


def fused_new_spread(
    project_root: Path,
    scenario_id: str,
    cutoff_step: int,
    artifact: dict[str, Any],
    baseline_30: np.ndarray,
    baseline_60: np.ndarray,
    fields: TerrainFields | None = None,
    calibration: TransitionCalibration | None = None,
    forensic_metadata: dict[str, Any] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Return fused new-30m and new-60m probabilities from calibrated physics and baseline."""
    raw_config = artifact["physics_config"]
    config = PhysicsForecastConfig(**raw_config)
    raw = physics_forecast_for_checkpoint(
        project_root,
        scenario_id,
        cutoff_step,
        fields=fields,
        calibration=calibration,
        config=config,
    )
    calibrators = artifact["calibrators"]
    calibrated_30 = apply_recalibrator(raw["new_30m"], calibrators["new_30m"])
    calibrated_60 = apply_recalibrator(raw["new_60m"], calibrators["new_60m"])
    weight_30 = float(artifact["fusion_weights"]["new_30m"])
    weight_60 = float(artifact["fusion_weights"]["new_60m"])
    fused_30 = weight_30 * calibrated_30 + (1.0 - weight_30) * np.asarray(baseline_30, float)
    fused_60 = weight_60 * calibrated_60 + (1.0 - weight_60) * np.asarray(baseline_60, float)
    if forensic_metadata is not None:
        forensic_metadata.update(
            {
                "physics_weight_30m": weight_30,
                "physics_weight_60m": weight_60,
                "physics_config": asdict(config),
            }
        )
    return np.clip(fused_30, 0.0, 1.0), np.clip(fused_60, 0.0, 1.0)


def validate_fusion_artifact(artifact: dict[str, Any]) -> None:
    if artifact.get("authorized_scenarios") != ["CAL01"]:
        raise ForecastError("fusion artifact must be authorised for CAL01 only")
    for key in ("new_30m", "new_60m"):
        weight = artifact.get("fusion_weights", {}).get(key)
        if weight is None or not 0.0 <= float(weight) <= 1.0:
            raise ForecastError(f"fusion weight for {key} is invalid")
        calibrator = artifact.get("calibrators", {}).get(key, {})
        if not all(
            math.isfinite(float(calibrator.get(k, float("nan")))) for k in ("slope", "intercept")
        ):
            raise ForecastError(f"calibrator for {key} is invalid")
    if CELL_COUNT != 4096:
        raise ForecastError("grid contract changed unexpectedly")
