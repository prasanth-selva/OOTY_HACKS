"""Bounded rolling-origin model comparison for FIRELINE probability targets."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    ExtraTreesClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.impute import SimpleImputer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    log_loss,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

RANDOM_SEED = 2026
CANDIDATES = (
    "logistic",
    "random_forest",
    "extra_trees",
    "hist_gradient_boosting",
    "xgboost",
)
DEVELOPMENT_CUTOFFS = (30, 42, 54)
INSPECTED_EVALUATION_CUTOFF = 66


def _preprocessor(
    numeric_features: tuple[str, ...],
    categorical_features: tuple[str, ...],
    scale: bool,
) -> ColumnTransformer:
    numeric_steps: list[tuple[str, Any]] = [
        ("impute", SimpleImputer(strategy="median", keep_empty_features=True))
    ]
    if scale:
        numeric_steps.append(("scale", StandardScaler()))
    return ColumnTransformer(
        [
            ("numeric", Pipeline(numeric_steps), list(numeric_features)),
            (
                "category",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="most_frequent")),
                        ("encode", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
                    ]
                ),
                list(categorical_features),
            ),
        ]
    )


def candidate_pipeline(
    name: str,
    labels: pd.Series,
    numeric_features: tuple[str, ...],
    categorical_features: tuple[str, ...],
) -> Pipeline:
    positives = max(int(labels.sum()), 1)
    negatives = max(int(len(labels) - positives), 1)
    ratio = negatives / positives
    if name == "logistic":
        estimator: Any = LogisticRegression(
            max_iter=600,
            solver="liblinear",
            random_state=RANDOM_SEED,
        )
        scale = True
    elif name == "random_forest":
        estimator = RandomForestClassifier(
            n_estimators=180,
            min_samples_leaf=8,
            max_features=0.65,
            class_weight="balanced_subsample",
            n_jobs=2,
            random_state=RANDOM_SEED,
        )
        scale = False
    elif name == "extra_trees":
        estimator = ExtraTreesClassifier(
            n_estimators=220,
            min_samples_leaf=8,
            max_features=0.75,
            class_weight="balanced",
            n_jobs=2,
            random_state=RANDOM_SEED,
        )
        scale = False
    elif name == "hist_gradient_boosting":
        estimator = HistGradientBoostingClassifier(
            max_iter=180,
            max_leaf_nodes=31,
            learning_rate=0.06,
            l2_regularization=1.0,
            class_weight="balanced",
            random_state=RANDOM_SEED,
        )
        scale = False
    elif name == "xgboost":
        estimator = XGBClassifier(
            n_estimators=200,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.85,
            colsample_bytree=0.80,
            min_child_weight=8,
            reg_lambda=2.0,
            scale_pos_weight=ratio,
            n_jobs=2,
            random_state=RANDOM_SEED,
            eval_metric="logloss",
        )
        scale = False
    else:
        raise ValueError(f"unknown candidate model {name!r}")
    return Pipeline(
        [
            ("features", _preprocessor(numeric_features, categorical_features, scale)),
            ("model", estimator),
        ]
    )


def _fit_isotonic(probabilities: np.ndarray, labels: np.ndarray) -> IsotonicRegression:
    return IsotonicRegression(out_of_bounds="clip", y_min=1e-5, y_max=1.0 - 1e-5).fit(
        np.asarray(probabilities, dtype=float), np.asarray(labels, dtype=int)
    )


def crossfit_isotonic(
    probabilities: np.ndarray,
    labels: np.ndarray,
    fold_ids: np.ndarray,
) -> np.ndarray:
    calibrated = np.empty(len(labels), dtype=float)
    for fold in np.unique(fold_ids):
        fit_mask = fold_ids != fold
        score_mask = fold_ids == fold
        calibrator = _fit_isotonic(probabilities[fit_mask], labels[fit_mask])
        calibrated[score_mask] = calibrator.predict(probabilities[score_mask])
    return np.clip(calibrated, 1e-5, 1.0 - 1e-5)


def select_threshold(labels: np.ndarray, probabilities: np.ndarray) -> float:
    precision, recall, thresholds = precision_recall_curve(labels, probabilities)
    if thresholds.size == 0:
        return 0.5
    f1 = 2.0 * precision[:-1] * recall[:-1] / np.maximum(precision[:-1] + recall[:-1], 1e-12)
    return float(thresholds[int(np.nanargmax(f1))])


def probability_metrics(
    labels: np.ndarray,
    probabilities: np.ndarray,
    threshold: float,
    climatology: np.ndarray | None = None,
) -> dict[str, Any]:
    truth = np.asarray(labels, dtype=int)
    scores = np.clip(np.asarray(probabilities, dtype=float), 1e-6, 1.0 - 1e-6)
    predicted = scores >= float(threshold)
    brier = float(brier_score_loss(truth, scores))
    result: dict[str, Any] = {
        "prevalence": float(truth.mean()),
        "positive_count": int(truth.sum()),
        "row_count": int(len(truth)),
        "brier_score": brier,
        "log_loss": float(log_loss(truth, scores, labels=[0, 1])),
        "precision": float(precision_score(truth, predicted, zero_division=0)),
        "recall": float(recall_score(truth, predicted, zero_division=0)),
        "f1": float(f1_score(truth, predicted, zero_division=0)),
        "pr_auc": float(average_precision_score(truth, scores)),
        "roc_auc": float(roc_auc_score(truth, scores)) if len(np.unique(truth)) == 2 else None,
        "threshold": float(threshold),
        "confusion_matrix": confusion_matrix(truth, predicted, labels=[0, 1]).tolist(),
    }
    bin_edges = np.linspace(0.0, 1.0, 11)
    bin_ids = np.minimum(np.digitize(scores, bin_edges[1:-1]), 9)
    result["calibration_curve"] = [
        {
            "mean_predicted_probability": float(scores[bin_ids == index].mean()),
            "observed_frequency": float(truth[bin_ids == index].mean()),
            "count": int((bin_ids == index).sum()),
        }
        for index in range(10)
        if (bin_ids == index).any()
    ]
    curve_precision, curve_recall, curve_thresholds = precision_recall_curve(truth, scores)
    curve_indices = np.unique(
        np.linspace(0, max(len(curve_thresholds) - 1, 0), min(50, len(curve_thresholds))).astype(
            int
        )
    )
    result["precision_recall_curve"] = [
        {
            "threshold": float(curve_thresholds[index]),
            "precision": float(curve_precision[index]),
            "recall": float(curve_recall[index]),
        }
        for index in curve_indices
    ]
    if climatology is not None:
        climate_brier = float(brier_score_loss(truth, climatology))
        result["climatology_brier"] = climate_brier
        result["brier_skill_score"] = (
            float(1.0 - brier / climate_brier) if climate_brier > 0 else None
        )
    return result


def evaluate_target(
    labelled: pd.DataFrame,
    target: str,
    features: tuple[str, ...],
    numeric_features: tuple[str, ...],
    categorical_features: tuple[str, ...],
) -> dict[str, Any]:
    """Compare fixed variants on rolling origins and fit the selected deployment model."""
    candidate_reports: dict[str, Any] = {}
    candidate_runtime: dict[str, float] = {}
    candidate_oof: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    for name in CANDIDATES:
        started = time.perf_counter()
        raw_parts: list[np.ndarray] = []
        label_parts: list[np.ndarray] = []
        fold_parts: list[np.ndarray] = []
        climate_parts: list[np.ndarray] = []
        fold_reports: list[dict[str, Any]] = []
        for validation_cutoff in DEVELOPMENT_CUTOFFS:
            train = labelled.loc[labelled["cutoff_step"].lt(validation_cutoff)]
            validation = labelled.loc[labelled["cutoff_step"].eq(validation_cutoff)]
            model = candidate_pipeline(
                name, train[target], numeric_features, categorical_features
            ).fit(train[list(features)], train[target])
            raw = model.predict_proba(validation[list(features)])[:, 1]
            labels = validation[target].to_numpy(dtype=int)
            prevalence = float(train[target].mean())
            climate = np.full(len(validation), prevalence, dtype=float)
            raw_parts.append(raw)
            label_parts.append(labels)
            fold_parts.append(np.full(len(validation), validation_cutoff, dtype=int))
            climate_parts.append(climate)
            fold_reports.append(
                {
                    "training_cutoffs": sorted(train["cutoff_step"].unique().astype(int).tolist()),
                    "validation_cutoff": validation_cutoff,
                    "training_rows": int(len(train)),
                    "validation_rows": int(len(validation)),
                    "raw": probability_metrics(labels, raw, 0.5, climate),
                }
            )
        raw_all = np.concatenate(raw_parts)
        labels_all = np.concatenate(label_parts)
        folds_all = np.concatenate(fold_parts)
        climate_all = np.concatenate(climate_parts)
        calibrated = crossfit_isotonic(raw_all, labels_all, folds_all)
        threshold = select_threshold(labels_all, calibrated)
        report = probability_metrics(labels_all, calibrated, threshold, climate_all)
        report["raw"] = probability_metrics(labels_all, raw_all, 0.5, climate_all)
        report["folds"] = fold_reports
        report["calibration"] = "leave-one-checkpoint-out monotone isotonic"
        report["calibrated_folds"] = [
            {
                "validation_cutoff": int(fold),
                **probability_metrics(
                    labels_all[folds_all == fold],
                    calibrated[folds_all == fold],
                    threshold,
                    climate_all[folds_all == fold],
                ),
            }
            for fold in np.unique(folds_all)
        ]
        candidate_reports[name] = report
        candidate_runtime[name] = time.perf_counter() - started
        candidate_oof[name] = (raw_all, labels_all, folds_all, climate_all)

    admissible = [
        name
        for name, report in candidate_reports.items()
        if report.get("brier_skill_score") is not None
        and float(report["brier_skill_score"]) >= 0.0
        and report.get("roc_auc") is not None
        and float(report["roc_auc"]) >= 0.5
    ]
    if not admissible:
        admissible = ["logistic"]
    if target == "affected_now":
        selected_name = min(admissible, key=lambda item: candidate_reports[item]["brier_score"])
        selection_rule = "minimum rolling cross-calibrated Brier among admissible candidates"
    else:
        selected_name = max(admissible, key=lambda item: candidate_reports[item]["pr_auc"])
        selection_rule = (
            "maximum rolling PR-AUC subject to non-negative Brier skill and ROC-AUC>=0.5"
        )

    selected_raw, selected_labels, _, _ = candidate_oof[selected_name]
    development_calibrator = _fit_isotonic(selected_raw, selected_labels)
    threshold = float(candidate_reports[selected_name]["threshold"])
    train_before_66 = labelled.loc[labelled["cutoff_step"].lt(INSPECTED_EVALUATION_CUTOFF)]
    inspected = labelled.loc[labelled["cutoff_step"].eq(INSPECTED_EVALUATION_CUTOFF)]
    evaluation_model = candidate_pipeline(
        selected_name,
        train_before_66[target],
        numeric_features,
        categorical_features,
    ).fit(train_before_66[list(features)], train_before_66[target])
    inspected_raw = evaluation_model.predict_proba(inspected[list(features)])[:, 1]
    inspected_probability = development_calibrator.predict(inspected_raw)
    inspected_climate = np.full(len(inspected), float(train_before_66[target].mean()))
    inspected_report = probability_metrics(
        inspected[target].to_numpy(dtype=int),
        inspected_probability,
        threshold,
        inspected_climate,
    )

    deployment_raw = np.concatenate([selected_raw, inspected_raw])
    deployment_labels = np.concatenate([selected_labels, inspected[target].to_numpy(dtype=int)])
    deployment_calibrator = _fit_isotonic(deployment_raw, deployment_labels)
    deployment_model = candidate_pipeline(
        selected_name, labelled[target], numeric_features, categorical_features
    ).fit(labelled[list(features)], labelled[target])
    return {
        "selected_model": selected_name,
        "selection_rule": selection_rule,
        "selected_threshold": threshold,
        "development": candidate_reports,
        "candidate_runtime_seconds": candidate_runtime,
        "inspected_checkpoint_66": inspected_report,
        "deployment_model": deployment_model,
        "deployment_calibrator": deployment_calibrator,
        "development_probabilities": development_calibrator.predict(selected_raw),
        "development_crossfit_probabilities": crossfit_isotonic(
            selected_raw,
            selected_labels,
            candidate_oof[selected_name][2],
        ),
        "development_labels": selected_labels,
        "development_fold_ids": candidate_oof[selected_name][2],
        "inspected_probabilities": inspected_probability,
        "inspected_labels": inspected[target].to_numpy(dtype=int),
    }
