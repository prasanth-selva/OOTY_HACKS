"""CAL01-only predictive training and provisional blind export."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    log_loss,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from fireline.intelligence.blackout import load_reconstruction
from fireline.intelligence.features import SPATIAL_FEATURES, engineer_spatial_features

TARGETS = ("burning_now", "affected_now", "new_affected_3", "new_affected_6")
PROBABILITY_COLUMNS = (
    "probability_active_burning",
    "probability_cumulative_affected",
    "probability_new_affected_30m",
    "probability_new_affected_60m",
)
BASE_NUMERIC_FEATURES = (
    "cutoff_step",
    "x_m",
    "y_m",
    "elevation",
    "fuel_density",
    "fuel_moisture",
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
    "neighbor_observation_count",
    "state_confidence",
    "uncertainty",
    "weather_observation_count",
    "weather_age_steps",
    "weather_confidence",
    "wind_speed_ms",
    "wind_from_sin",
    "wind_from_cos",
    "temperature_c",
    "humidity_fraction",
)
NUMERIC_FEATURES = BASE_NUMERIC_FEATURES + SPATIAL_FEATURES
CATEGORICAL_FEATURES = ("land_cover",)
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES
RANDOM_SEED = 2026


class PredictionError(ValueError):
    """Raised for unsafe training or invalid forecast exports."""


@dataclass(frozen=True)
class TrainingResult:
    model_path: str
    metadata_path: str
    evaluation_path: str
    validation_cutoff: int
    elapsed_seconds: float


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_feature_frame(project_root: Path, scenario_id: str, cutoffs: list[int]) -> pd.DataFrame:
    root = Path(project_root).resolve()
    catalog = pd.read_parquet(root / "datasets" / "processed" / "scenario_catalog.parquet")
    scenario = catalog.loc[catalog["scenario_id"].eq(scenario_id)]
    if len(scenario) != 1:
        raise PredictionError(f"scenario catalog has no unique row for {scenario_id!r}")
    ignition_cell = str(scenario.iloc[0]["initial_ignition_cell"])
    ignition_index = int(ignition_cell.removeprefix("C"))
    initial_step = int(scenario.iloc[0]["initial_step"])
    frames = [
        engineer_spatial_features(
            load_reconstruction(root, scenario_id, cutoff),
            ignition_cell_index=ignition_index,
            initial_step=initial_step,
        )
        for cutoff in cutoffs
    ]
    result = pd.concat(frames, ignore_index=True)
    missing = sorted(set(FEATURES) - set(result.columns))
    if missing:
        raise PredictionError(f"reconstruction missing features: {missing}")
    return result


def _pipeline() -> Pipeline:
    transform = ColumnTransformer(
        [
            (
                "numeric",
                Pipeline(
                    [
                        ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                        ("scale", StandardScaler()),
                    ]
                ),
                list(NUMERIC_FEATURES),
            ),
            (
                "category",
                Pipeline(
                    [
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        ("encode", OneHotEncoder(handle_unknown="ignore")),
                    ]
                ),
                list(CATEGORICAL_FEATURES),
            ),
        ]
    )
    return Pipeline(
        [
            ("features", transform),
            (
                "model",
                LogisticRegression(
                    max_iter=400,
                    solver="liblinear",
                    random_state=RANDOM_SEED,
                ),
            ),
        ]
    )


def _ece(y_true: np.ndarray, probabilities: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0.0, 1.0, bins + 1)
    indices = np.minimum(np.digitize(probabilities, edges[1:-1]), bins - 1)
    error = 0.0
    for index in range(bins):
        mask = indices == index
        if mask.any():
            bin_gap = float(y_true[mask].mean() - probabilities[mask].mean())
            error += float(mask.mean()) * abs(bin_gap)
    return error


def _metrics(y_true: pd.Series, probabilities: np.ndarray) -> dict[str, Any]:
    truth = y_true.to_numpy(dtype=int)
    predicted = probabilities >= 0.5
    result: dict[str, Any] = {
        "positive_count": int(truth.sum()),
        "row_count": int(len(truth)),
        "brier_score": float(brier_score_loss(truth, probabilities)),
        "log_loss": float(log_loss(truth, probabilities, labels=[0, 1])),
        "precision": float(precision_score(truth, predicted, zero_division=0)),
        "recall": float(recall_score(truth, predicted, zero_division=0)),
        "f1": float(f1_score(truth, predicted, zero_division=0)),
        "pr_auc": float(average_precision_score(truth, probabilities)),
        "ece_10_bin": _ece(truth, probabilities),
        "confusion_matrix": confusion_matrix(truth, predicted, labels=[0, 1]).tolist(),
    }
    result["roc_auc"] = (
        float(roc_auc_score(truth, probabilities)) if len(np.unique(truth)) == 2 else None
    )
    return result


def _attach_truth(features: pd.DataFrame, truth: pd.DataFrame) -> pd.DataFrame:
    if set(truth["scenario_id"].unique()) != {"CAL01"}:
        raise PredictionError("training truth must contain CAL01 only")
    columns = ["scenario_id", "cutoff_step", "cell_id", *TARGETS]
    merged = features.merge(
        truth[columns], on=["scenario_id", "cutoff_step", "cell_id"], validate="one_to_one"
    )
    if len(merged) != len(features):
        raise PredictionError("truth does not cover every CAL01 feature row")
    return merged


def train_models(project_root: Path) -> TrainingResult:
    start = time.perf_counter()
    root = project_root.resolve()
    processed = root / "datasets" / "processed"
    truth = pd.read_parquet(processed / "calibration_truth.parquet")
    checkpoints = pd.read_parquet(processed / "checkpoints.parquet")
    cutoffs = sorted(
        checkpoints.loc[checkpoints["scenario_id"].eq("CAL01"), "cutoff_step"].astype(int).tolist()
    )
    if len(cutoffs) < 2:
        raise PredictionError("at least two CAL01 checkpoints are required for forward validation")
    features = build_feature_frame(root, "CAL01", cutoffs)
    labelled = _attach_truth(features, truth)
    validation_cutoff = cutoffs[-1]
    from fireline.intelligence.model_research import evaluate_target, probability_metrics

    research: dict[str, dict[str, Any]] = {}
    final_models: dict[str, Pipeline] = {}
    calibrators: dict[str, Any] = {}
    thresholds: dict[str, float] = {}
    selected_predictors: dict[str, str] = {}
    feature_importance: dict[str, list[dict[str, Any]]] = {}
    evaluation_targets: dict[str, Any] = {}
    for target in TARGETS:
        result = evaluate_target(
            labelled,
            target,
            FEATURES,
            NUMERIC_FEATURES,
            CATEGORICAL_FEATURES,
        )
        research[target] = result
        model = result["deployment_model"]
        final_models[target] = model
        calibrators[target] = result["deployment_calibrator"]
        thresholds[target] = float(result["selected_threshold"])
        selected_predictors[target] = str(result["selected_model"])
        names = model.named_steps["features"].get_feature_names_out()
        estimator = model.named_steps["model"]
        if hasattr(estimator, "coef_"):
            importance_values = np.abs(np.asarray(estimator.coef_[0], dtype=float))
            importance_name = "absolute_coefficient"
        else:
            importance_values = np.asarray(estimator.feature_importances_, dtype=float)
            importance_name = "feature_importance"
        order = np.argsort(importance_values)[::-1][:20]
        feature_importance[target] = [
            {
                "feature": str(names[index]),
                importance_name: float(importance_values[index]),
            }
            for index in order
        ]
        evaluation_targets[target] = {
            "selected_predictor": result["selected_model"],
            "selected_threshold": result["selected_threshold"],
            "selection_rule": result["selection_rule"],
            "development": result["development"],
            "candidate_runtime_seconds": result["candidate_runtime_seconds"],
            "inspected_checkpoint_66": result["inspected_checkpoint_66"],
        }

    # Select physics fusion only on the development cutoff, using the selected ML model as the
    # baseline. A zero weight is a valid, explicit outcome when physics adds no Brier skill.
    from fireline.intelligence.forecast import (
        FUSION_WEIGHT_GRID,
        PhysicsForecastConfig,
        apply_recalibrator,
        calibrate_physics_fusion,
        physics_forecast_for_checkpoint,
        validate_fusion_artifact,
    )

    fusion_artifact = calibrate_physics_fusion(root, write_artifact=False)
    development_cutoff = int(fusion_artifact["validation_cutoff"])
    physics_development = physics_forecast_for_checkpoint(
        root,
        "CAL01",
        development_cutoff,
        config=PhysicsForecastConfig(**fusion_artifact["physics_config"]),
    )
    physics_inspected = physics_forecast_for_checkpoint(
        root,
        "CAL01",
        validation_cutoff,
        config=PhysicsForecastConfig(**fusion_artifact["physics_config"]),
    )
    fusion_artifact["weight_selection"] = {}
    fusion_artifact["holdout"] = {}
    for key, target, physics_key in (
        ("new_30m", "new_affected_3", "new_30m"),
        ("new_60m", "new_affected_6", "new_60m"),
    ):
        result = research[target]
        fold_ids = np.asarray(result["development_fold_ids"], dtype=int)
        fold_mask = fold_ids == development_cutoff
        ml_development = np.asarray(result["development_crossfit_probabilities"], dtype=float)[
            fold_mask
        ]
        labels_development = np.asarray(result["development_labels"], dtype=int)[fold_mask]
        physics_probability = apply_recalibrator(
            physics_development[physics_key],
            fusion_artifact["calibrator_selection"][key],
        )
        ml_development_metrics = probability_metrics(
            labels_development,
            ml_development,
            thresholds[target],
        )
        ml_pr_auc = float(ml_development_metrics["pr_auc"])
        ml_roc_auc = float(ml_development_metrics["roc_auc"])
        rows = []
        for weight in FUSION_WEIGHT_GRID:
            fused = weight * physics_probability + (1.0 - weight) * ml_development
            fused_metrics = probability_metrics(
                labels_development,
                fused,
                thresholds[target],
            )
            rows.append(
                {
                    "weight_on_physics": float(weight),
                    "brier_score": fused_metrics["brier_score"],
                    "pr_auc": fused_metrics["pr_auc"],
                    "roc_auc": fused_metrics["roc_auc"],
                }
            )
        admissible_rows = [
            row
            for row in rows
            if float(row["pr_auc"]) >= 0.98 * ml_pr_auc
            and float(row["roc_auc"]) >= 0.98 * ml_roc_auc
        ]
        selected_row = min(admissible_rows, key=lambda item: item["brier_score"])
        selected_weight = float(selected_row["weight_on_physics"])
        fusion_artifact["fusion_weights"][key] = selected_weight
        fusion_artifact["weight_selection"][key] = {
            "protocol": "selected model versus calibrated physics on development cutoff 54",
            "constraint": "retain >=98% of ML PR-AUC and ROC-AUC",
            "validation_cutoff": development_cutoff,
            "brier_by_weight": rows,
            "selected_weight_on_physics": selected_weight,
        }
        ml_inspected = np.asarray(result["inspected_probabilities"], dtype=float)
        labels_inspected = np.asarray(result["inspected_labels"], dtype=int)
        physics_probability_inspected = apply_recalibrator(
            physics_inspected[physics_key], fusion_artifact["calibrators"][key]
        )
        fused_inspected = (
            selected_weight * physics_probability_inspected + (1.0 - selected_weight) * ml_inspected
        )
        inspected_climate = np.full(len(labels_inspected), float(labelled[target].mean()))
        fusion_artifact["holdout"][target] = {
            "status": "previously_inspected_evaluation_not_pristine",
            "holdout_cutoff": validation_cutoff,
            "fusion_weight_on_physics": selected_weight,
            "ml_selected": probability_metrics(
                labels_inspected, ml_inspected, thresholds[target], inspected_climate
            ),
            "physics_calibrated": probability_metrics(
                labels_inspected,
                physics_probability_inspected,
                thresholds[target],
                inspected_climate,
            ),
            "fused_selected": probability_metrics(
                labels_inspected, fused_inspected, thresholds[target], inspected_climate
            ),
        }
    validate_fusion_artifact(fusion_artifact)
    model_dir = root / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    (model_dir / "physics_fusion.json").write_text(
        json.dumps(fusion_artifact, indent=2, sort_keys=True) + "\n"
    )

    inventory = root / "datasets" / "metadata" / "generated" / "dataset_inventory.json"
    archive_fingerprint = json.loads(inventory.read_text())["archive_sha256"]
    evaluation_dir = root / "evaluation"
    evaluation_dir.mkdir(parents=True, exist_ok=True)
    model_path = model_dir / "blackout_logistic.joblib"
    metadata_path = model_dir / "blackout_logistic.metadata.json"
    evaluation_path = evaluation_dir / "model_evaluation.json"
    bundle = {
        "models": final_models,
        "calibrators": calibrators,
        "thresholds": thresholds,
        "features": list(FEATURES),
        "targets": list(TARGETS),
        "random_seed": RANDOM_SEED,
        "authorized_training_scenarios": ["CAL01"],
        "selected_predictors": selected_predictors,
        "fusion_weights": fusion_artifact["fusion_weights"],
        "fusion_artifact_version": fusion_artifact["artifact_version"],
    }
    joblib.dump(bundle, model_path, compress=3)
    metadata = {
        "model_version": "blackout-rolling-origin-v2",
        "model_type": "rolling_origin_selected_calibrated_ensemble",
        "authorized_training_scenarios": ["CAL01"],
        "selected_predictors": selected_predictors,
        "selected_thresholds": thresholds,
        "feature_schema": list(FEATURES),
        "random_seed": RANDOM_SEED,
        "dataset_archive_sha256": archive_fingerprint,
        "model_sha256": _sha256(model_path),
        "validation": {
            "method": "rolling_origin_development_with_previously_inspected_checkpoint_66",
            "development_cutoffs": [30, 42, 54],
            "inspected_evaluation_cutoff": 66,
            "targets": evaluation_targets,
        },
        "physics_fusion": {
            "artifact_version": fusion_artifact["artifact_version"],
            "fusion_weights": fusion_artifact["fusion_weights"],
            "holdout": fusion_artifact["holdout"],
            "validation_cutoff": fusion_artifact["validation_cutoff"],
            "holdout_cutoff": fusion_artifact["holdout_cutoff"],
            "calibrators": fusion_artifact["calibrators"],
            "physics_config": fusion_artifact["physics_config"],
        },
        "feature_importance": feature_importance,
        "limitations": [
            "Synthetic benchmark only; not validated for real-world wildfire prediction.",
            "Only one labelled scenario is supplied; the final checkpoint is a temporal "
            "holdout, not an independent event.",
        ],
    }
    metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")
    evaluation_output = {
        "protocol": {
            "method": "rolling_origin",
            "development_cutoffs": [30, 42, 54],
            "inspected_evaluation_cutoff": 66,
            "checkpoint_66_status": "previously_inspected_not_independent",
        },
        "targets": evaluation_targets,
        "physics_fusion": {
            "fusion_weights": fusion_artifact["fusion_weights"],
            "weight_selection": fusion_artifact["weight_selection"],
            "holdout": fusion_artifact["holdout"],
            "protocol": {
                "calibrator_selection_cutoffs": [18, 30, 42],
                "weight_validation_cutoff": development_cutoff,
                "calibrator_fit_cutoffs": fusion_artifact["training_cutoffs"],
                "holdout_cutoff": fusion_artifact["holdout_cutoff"],
            },
        },
    }
    baseline_manifest = root / "evaluation" / "baselines" / "pre_optimization_manifest.json"
    if baseline_manifest.is_file():
        baseline_metrics = json.loads(baseline_manifest.read_text()).get("model_metrics", {})
        evaluation_output["baseline_checkpoint_66"] = baseline_metrics
        evaluation_output["before_after_checkpoint_66"] = {
            target: {
                "before": baseline_metrics.get(target),
                "after": evaluation_targets[target]["inspected_checkpoint_66"],
                "status": "checkpoint 66 previously inspected; comparison is regression evidence",
            }
            for target in TARGETS
        }
    evaluation_path.write_text(json.dumps(evaluation_output, indent=2, sort_keys=True) + "\n")
    return TrainingResult(
        str(model_path),
        str(metadata_path),
        str(evaluation_path),
        validation_cutoff,
        time.perf_counter() - start,
    )


def project_probabilities(raw: np.ndarray) -> np.ndarray:
    """Project four target probabilities onto official logical constraints."""
    values = np.clip(np.asarray(raw, dtype=float), 0.0, 1.0)
    if values.ndim != 2 or values.shape[1] != 4:
        raise PredictionError("probability matrix must have four columns")
    active = np.minimum(values[:, 0], values[:, 1])
    affected = np.maximum(values[:, 1], active)
    unaffected = 1.0 - affected
    new_30 = np.minimum(values[:, 2], unaffected)
    new_60 = np.minimum(np.maximum(values[:, 3], new_30), unaffected)
    return np.column_stack([active, affected, new_30, new_60])


def validate_export(frame: pd.DataFrame, expected_rows: int | None = None) -> None:
    required = {"scenario_id", "cutoff_step", "cell_id", *PROBABILITY_COLUMNS}
    if not required.issubset(frame.columns):
        raise PredictionError(f"export missing columns {sorted(required - set(frame.columns))}")
    if expected_rows is not None and len(frame) != expected_rows:
        raise PredictionError(f"export has {len(frame)} rows; expected {expected_rows}")
    if frame.duplicated(["scenario_id", "cutoff_step", "cell_id"]).any():
        raise PredictionError("export contains duplicate scenario/checkpoint/cell rows")
    probabilities = frame[list(PROBABILITY_COLUMNS)].to_numpy(dtype=float)
    if not np.isfinite(probabilities).all() or ((probabilities < 0) | (probabilities > 1)).any():
        raise PredictionError("export probabilities must be finite and within [0,1]")
    if (probabilities[:, 0] > probabilities[:, 1] + 1e-12).any():
        raise PredictionError("active probability exceeds cumulative affected probability")
    if (probabilities[:, 2] > probabilities[:, 3] + 1e-12).any():
        raise PredictionError("30-minute spread exceeds 60-minute spread")
    if (probabilities[:, 3] > 1.0 - probabilities[:, 1] + 1e-12).any():
        raise PredictionError("new spread exceeds current unaffected probability")


def load_trusted_bundle(project_root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load the trained bundle only after verifying its fingerprint against metadata."""
    root = Path(project_root).resolve()
    model_path = root / "models" / "blackout_logistic.joblib"
    metadata_path = root / "models" / "blackout_logistic.metadata.json"
    if not model_path.is_file() or not metadata_path.is_file():
        raise FileNotFoundError("run `fireline train` first")
    metadata = json.loads(metadata_path.read_text())
    if metadata.get("model_sha256") != _sha256(model_path):
        raise PredictionError("model fingerprint does not match trusted training metadata")
    bundle = joblib.load(model_path)
    if bundle.get("authorized_training_scenarios") != ["CAL01"]:
        raise PredictionError("model provenance is not CAL01-only")
    return bundle, metadata


def _bundle_probability(bundle: dict[str, Any], target: str, features: pd.DataFrame) -> np.ndarray:
    """Apply the persisted model and monotone calibration for one target."""
    model = bundle["models"][target]
    raw = model.predict_proba(features[list(bundle["features"])])[:, 1]
    calibrator = bundle.get("calibrators", {}).get(target)
    if calibrator is not None:
        raw = calibrator.predict(raw)
    return np.clip(np.asarray(raw, dtype=float), 0.0, 1.0)


def predict_checkpoint(project_root: Path, scenario_id: str, cutoff_step: int) -> pd.DataFrame:
    """Predict the four official probability targets for one checkpoint.

    Uses the persisted validation-selected ML predictors plus the validated physics fusion for
    new-spread horizons. Only packets available at ``cutoff_step`` enter the reconstruction.
    """
    root = Path(project_root).resolve()
    bundle, _ = load_trusted_bundle(root)
    features = build_feature_frame(root, scenario_id, [cutoff_step])
    columns = []
    for target in TARGETS:
        columns.append(_bundle_probability(bundle, target, features))
    raw = np.column_stack(columns)
    fusion_weights = bundle.get("fusion_weights") or {}
    fusion_layers: dict[str, list[float]] = {}
    if (
        float(fusion_weights.get("new_30m", 0.0)) > 0
        or float(fusion_weights.get("new_60m", 0.0)) > 0
    ):
        from fireline.intelligence.forecast import (
            PhysicsForecastConfig,
            apply_recalibrator,
            fused_new_spread,
            load_physics_fusion,
            physics_forecast_for_checkpoint,
        )

        artifact = load_physics_fusion(root)
        if artifact is None:
            raise PredictionError("physics fusion artifact is missing")
        fused_30, fused_60 = fused_new_spread(
            root, scenario_id, cutoff_step, artifact, raw[:, 2], raw[:, 3]
        )
        raw[:, 2] = fused_30
        raw[:, 3] = fused_60
        physics = physics_forecast_for_checkpoint(
            root,
            scenario_id,
            cutoff_step,
            config=PhysicsForecastConfig(**artifact["physics_config"]),
        )
        calibration = artifact["calibrators"]
        fusion_layers = {
            "physics_raw_new_30m": physics["new_30m"].tolist(),
            "physics_raw_new_60m": physics["new_60m"].tolist(),
            "physics_calibrated_new_30m": apply_recalibrator(
                physics["new_30m"], calibration["new_30m"]
            ).tolist(),
            "physics_calibrated_new_60m": apply_recalibrator(
                physics["new_60m"], calibration["new_60m"]
            ).tolist(),
        }
    projected = project_probabilities(raw)
    result = features[["scenario_id", "cutoff_step", "cell_id"]].copy()
    result[list(PROBABILITY_COLUMNS)] = projected
    result["reconstruction_active"] = features["active_probability"].to_numpy(dtype=float)
    result["reconstruction_affected"] = features["affected_probability"].to_numpy(dtype=float)
    for name, values in fusion_layers.items():
        result[name] = values
    return result.reset_index(drop=True)


def export_blind_predictions(project_root: Path, output: Path | None = None) -> Path:
    root = project_root.resolve()
    model_path = root / "models" / "blackout_logistic.joblib"
    metadata_path = root / "models" / "blackout_logistic.metadata.json"
    if not model_path.is_file() or not metadata_path.is_file():
        raise FileNotFoundError("run `fireline train` first")
    metadata = json.loads(metadata_path.read_text())
    if metadata.get("model_sha256") != _sha256(model_path):
        raise PredictionError("model fingerprint does not match trusted training metadata")
    bundle = joblib.load(model_path)
    if bundle.get("authorized_training_scenarios") != ["CAL01"]:
        raise PredictionError("model provenance is not CAL01-only")
    checkpoints = pd.read_parquet(root / "datasets" / "processed" / "checkpoints.parquet")
    frames: list[pd.DataFrame] = []
    for scenario in ("BLIND01", "BLIND02"):
        cutoffs = sorted(
            checkpoints.loc[checkpoints["scenario_id"].eq(scenario), "cutoff_step"]
            .astype(int)
            .tolist()
        )
        features = build_feature_frame(root, scenario, cutoffs)
        columns = []
        for target in TARGETS:
            columns.append(_bundle_probability(bundle, target, features))
        raw = np.column_stack(columns)
        fusion_weights = bundle.get("fusion_weights") or {}
        if (
            float(fusion_weights.get("new_30m", 0.0)) > 0
            or float(fusion_weights.get("new_60m", 0.0)) > 0
        ):
            from fireline.intelligence.forecast import fused_new_spread, load_physics_fusion

            artifact = load_physics_fusion(root)
            if artifact is None or artifact.get("artifact_version") != bundle.get(
                "fusion_artifact_version"
            ):
                raise PredictionError("physics fusion artifact is missing or has a wrong version")
            for internal_cutoff in sorted(features["cutoff_step"].unique().tolist()):
                mask = features["cutoff_step"].eq(internal_cutoff).to_numpy()
                subset = features.loc[mask]
                fused_30, fused_60 = fused_new_spread(
                    root,
                    scenario,
                    int(internal_cutoff),
                    artifact,
                    raw[mask, 2],
                    raw[mask, 3],
                )
                # Row order of the feature frame matches reconstruction cell order.
                del subset
                raw[mask, 2] = fused_30
                raw[mask, 3] = fused_60
        projected = project_probabilities(raw)
        prediction = features[["scenario_id", "cutoff_step", "cell_id"]].copy()
        prediction[list(PROBABILITY_COLUMNS)] = projected
        frames.append(prediction)
    export = pd.concat(frames, ignore_index=True).sort_values(
        ["scenario_id", "cutoff_step", "cell_id"]
    )
    validate_export(export, expected_rows=40960)
    destination = output or root / "outputs" / "blind_predictions_provisional.csv"
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    export.to_csv(destination, index=False, float_format="%.8f")
    destination.with_suffix(".csv.sha256").write_text(
        f"{_sha256(destination)}  {destination.name}\n"
    )
    return destination
