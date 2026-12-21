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

TARGETS = ("burning_now", "affected_now", "new_affected_3", "new_affected_6")
PROBABILITY_COLUMNS = (
    "probability_active_burning",
    "probability_cumulative_affected",
    "probability_new_affected_30m",
    "probability_new_affected_60m",
)
NUMERIC_FEATURES = (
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
    frames = [load_reconstruction(project_root, scenario_id, cutoff) for cutoff in cutoffs]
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
    train = labelled.loc[labelled["cutoff_step"].lt(validation_cutoff)]
    validation = labelled.loc[labelled["cutoff_step"].eq(validation_cutoff)]
    if train.empty or validation.empty:
        raise PredictionError("forward checkpoint split is empty")

    evaluation: dict[str, Any] = {
        "split": {
            "method": "forward_checkpoint_holdout",
            "training_cutoffs": cutoffs[:-1],
            "validation_cutoff": validation_cutoff,
            "training_rows": len(train),
            "validation_rows": len(validation),
        },
        "targets": {},
    }
    final_models: dict[str, Pipeline] = {}
    selected_predictors: dict[str, str] = {}
    feature_importance: dict[str, list[dict[str, Any]]] = {}
    for target in TARGETS:
        validation_model = _pipeline().fit(train[list(FEATURES)], train[target])
        probabilities = validation_model.predict_proba(validation[list(FEATURES)])[:, 1]
        baseline_column = {
            "burning_now": "active_probability",
            "affected_now": "affected_probability",
            "new_affected_3": "active_probability",
            "new_affected_6": "affected_probability",
        }[target]
        baseline = validation[baseline_column].to_numpy(dtype=float)
        logistic_metrics = _metrics(validation[target], probabilities)
        baseline_metrics = _metrics(validation[target], baseline)
        selected = (
            "logistic"
            if logistic_metrics["brier_score"] <= baseline_metrics["brier_score"]
            else "reconstruction_baseline"
        )
        selected_predictors[target] = selected
        evaluation["targets"][target] = {
            "logistic": logistic_metrics,
            "reconstruction_baseline": baseline_metrics,
            "selected_predictor": selected,
            "selection_metric": "brier_score",
        }
        final = _pipeline().fit(labelled[list(FEATURES)], labelled[target])
        final_models[target] = final
        names = final.named_steps["features"].get_feature_names_out()
        coefficients = final.named_steps["model"].coef_[0]
        order = np.argsort(np.abs(coefficients))[::-1][:15]
        feature_importance[target] = [
            {"feature": str(names[index]), "coefficient": float(coefficients[index])}
            for index in order
        ]

    # Physics-ML fusion: calibrate the physics ensemble on CAL01 and select fusion weights.
    from fireline.intelligence.forecast import calibrate_physics_fusion, validate_fusion_artifact

    fusion_artifact = calibrate_physics_fusion(root)
    validate_fusion_artifact(fusion_artifact)

    inventory = root / "datasets" / "metadata" / "generated" / "dataset_inventory.json"
    archive_fingerprint = json.loads(inventory.read_text())["archive_sha256"]
    model_dir = root / "models"
    evaluation_dir = root / "evaluation"
    model_dir.mkdir(parents=True, exist_ok=True)
    evaluation_dir.mkdir(parents=True, exist_ok=True)
    model_path = model_dir / "blackout_logistic.joblib"
    metadata_path = model_dir / "blackout_logistic.metadata.json"
    evaluation_path = evaluation_dir / "model_evaluation.json"
    bundle = {
        "models": final_models,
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
        "model_version": "blackout-logistic-v1",
        "model_type": "validation_selected_logistic_or_reconstruction_baseline",
        "authorized_training_scenarios": ["CAL01"],
        "selected_predictors": selected_predictors,
        "feature_schema": list(FEATURES),
        "random_seed": RANDOM_SEED,
        "dataset_archive_sha256": archive_fingerprint,
        "model_sha256": _sha256(model_path),
        "validation": evaluation,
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
        **evaluation,
        "physics_fusion": {
            "fusion_weights": fusion_artifact["fusion_weights"],
            "weight_selection": fusion_artifact["weight_selection"],
            "holdout": fusion_artifact["holdout"],
            "protocol": {
                "calibrator_selection_cutoffs": [18, 30, 42],
                "weight_validation_cutoff": fusion_artifact["validation_cutoff"],
                "calibrator_fit_cutoffs": fusion_artifact["training_cutoffs"],
                "holdout_cutoff": fusion_artifact["holdout_cutoff"],
            },
        },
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


def predict_checkpoint(project_root: Path, scenario_id: str, cutoff_step: int) -> pd.DataFrame:
    """Predict the four official probability targets for one checkpoint.

    Uses the persisted validation-selected ML predictors plus the validated physics fusion for
    new-spread horizons. Only packets available at ``cutoff_step`` enter the reconstruction.
    """
    root = Path(project_root).resolve()
    bundle, _ = load_trusted_bundle(root)
    features = build_feature_frame(root, scenario_id, [cutoff_step])
    baseline_columns = {
        "burning_now": "active_probability",
        "affected_now": "affected_probability",
        "new_affected_3": "active_probability",
        "new_affected_6": "affected_probability",
    }
    columns = []
    for target in TARGETS:
        if bundle["selected_predictors"][target] == "logistic":
            values = bundle["models"][target].predict_proba(features[list(FEATURES)])[:, 1]
        else:
            values = features[baseline_columns[target]].to_numpy(dtype=float)
        columns.append(values)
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
        baseline_columns = {
            "burning_now": "active_probability",
            "affected_now": "affected_probability",
            "new_affected_3": "active_probability",
            "new_affected_6": "affected_probability",
        }
        columns = []
        for target in TARGETS:
            if bundle["selected_predictors"][target] == "logistic":
                values = bundle["models"][target].predict_proba(features[list(FEATURES)])[:, 1]
            else:
                values = features[baseline_columns[target]].to_numpy(dtype=float)
            columns.append(values)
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
