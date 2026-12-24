#!/usr/bin/env python3
"""Validate an Adaption Invent artifact and compare assisted models with Phase 2."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from fireline.intelligence.model_research import evaluate_target, probability_metrics
from fireline.intelligence.prediction import (
    CATEGORICAL_FEATURES,
    FEATURES,
    NUMERIC_FEATURES,
    TARGETS,
    _attach_truth,
    _bundle_probability,
    build_feature_frame,
    load_trusted_bundle,
)

CASE_FEATURES = (
    "thermal_current",
    "thermal_peak",
    "observation_age_steps",
    "source_count",
    "sensor_reliability",
    "sensor_conflict",
    "observation_confidence",
    "sensor_coverage",
    "state_confidence",
    "uncertainty",
    "wind_speed_ms",
    "wind_from_sin",
    "wind_from_cos",
    "radial_speed_cells_per_step",
    "active_density_r2",
    "affected_density_r2",
    "coverage_density_r2",
    "distance_to_active_evidence",
    "wind_aligned_active",
    "wind_cross_active",
    "outward_slope",
    "fuel_continuity_r2",
    "moisture_mean_r2",
    "outward_moisture_gradient",
)
PROBABILITY_FEATURES = (
    "thermal_current",
    "thermal_peak",
    "sensor_reliability",
    "sensor_conflict",
    "observation_confidence",
    "sensor_coverage",
    "state_confidence",
    "uncertainty",
    "active_density_r2",
    "affected_density_r2",
    "coverage_density_r2",
    "wind_aligned_active",
    "wind_cross_active",
    "fuel_continuity_r2",
    "moisture_mean_r2",
)
FORBIDDEN_IDENTIFIERS = ("cal01", "blind01", "blind02")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _completion(row: dict[str, Any]) -> str:
    for key in ("enhanced_completion", "completion", "answer", "response"):
        value = row.get(key)
        if isinstance(value, str):
            return value
    raise ValueError("row has no generated completion field")


def _parse_json_object(text: str) -> dict[str, Any]:
    lowered = text.lower()
    if any(identifier in lowered for identifier in FORBIDDEN_IDENTIFIERS):
        raise ValueError("completion contains a prohibited competition scenario identifier")
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("completion does not contain a JSON object")
    value = json.loads(text[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("completion JSON is not an object")
    return value


def _validate_case(case: dict[str, Any]) -> dict[str, Any]:
    required = {"case_id", "land_cover", *CASE_FEATURES, *TARGETS}
    missing = sorted(required - set(case))
    if missing:
        raise ValueError(f"missing fields: {missing}")
    clean: dict[str, Any] = {"case_id": str(case["case_id"])}
    if not clean["case_id"]:
        raise ValueError("case_id is empty")
    land_cover = str(case["land_cover"]).lower()
    if land_cover not in {"forest", "shrub", "grass", "rock"}:
        raise ValueError("unsupported land_cover")
    clean["land_cover"] = land_cover
    for name in CASE_FEATURES:
        value = float(case[name])
        if not np.isfinite(value):
            raise ValueError(f"{name} is not finite")
        clean[name] = value
    for name in PROBABILITY_FEATURES:
        if not 0.0 <= clean[name] <= 1.0:
            raise ValueError(f"{name} is outside [0,1]")
    if not 0 <= clean["observation_age_steps"] <= 100:
        raise ValueError("observation_age_steps is outside [0,100]")
    if not 0 <= clean["source_count"] <= 16:
        raise ValueError("source_count is outside [0,16]")
    if not 0 <= clean["wind_speed_ms"] <= 60:
        raise ValueError("wind_speed_ms is outside [0,60]")
    if abs(clean["wind_from_sin"]) > 1 or abs(clean["wind_from_cos"]) > 1:
        raise ValueError("wind direction components are outside [-1,1]")
    if not 0 <= clean["radial_speed_cells_per_step"] <= 8:
        raise ValueError("radial_speed_cells_per_step is outside [0,8]")
    if not 0 <= clean["distance_to_active_evidence"] <= 100:
        raise ValueError("distance_to_active_evidence is outside [0,100]")
    if abs(clean["outward_slope"]) > 5 or abs(clean["outward_moisture_gradient"]) > 5:
        raise ValueError("gradient feature is physically implausible")
    for target in TARGETS:
        value = case[target]
        if isinstance(value, bool):
            value = int(value)
        if value not in (0, 1):
            raise ValueError(f"{target} is not binary")
        clean[target] = int(value)
    if clean["burning_now"] > clean["affected_now"]:
        raise ValueError("burning_now exceeds affected_now")
    if clean["new_affected_3"] > clean["new_affected_6"]:
        raise ValueError("30-minute label exceeds 60-minute label")
    if clean["affected_now"] and (clean["new_affected_3"] or clean["new_affected_6"]):
        raise ValueError("already affected case is labelled newly affected")
    clean["rationale"] = str(case.get("rationale", ""))[:1000]
    return clean


def _load_cases(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, line in enumerate(path.read_text(errors="replace").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            outer = json.loads(line)
            if not isinstance(outer, dict):
                raise ValueError("download row is not an object")
            case = _validate_case(_parse_json_object(_completion(outer)))
            fingerprint = hashlib.sha256(
                json.dumps(case, sort_keys=True).encode("utf-8")
            ).hexdigest()
            if fingerprint in seen:
                raise ValueError("exact duplicate case")
            seen.add(fingerprint)
            accepted.append(case)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            rejected.append({"line": index, "reason": str(exc)[:500]})
    return accepted, rejected


def _synthetic_frame(cases: list[dict[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame(cases)
    for feature in FEATURES:
        if feature not in frame:
            frame[feature] = np.nan
    frame["cutoff_step"] = 0
    frame["scenario_id"] = "ADAPTION_SYNTHETIC"
    frame["cell_id"] = [f"A{index:05d}" for index in range(len(frame))]
    return frame


def _align_synthetic_frame(frame: pd.DataFrame, official_columns: pd.Index) -> pd.DataFrame:
    """Align generated rows without pretending unavailable official metadata exists."""
    return frame.reindex(columns=official_columns)


def _selected_metrics(report: dict[str, Any]) -> dict[str, Any]:
    selected = str(report["selected_model"])
    return report["development"][selected]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset_id")
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.project_root.resolve()
    experiment_dir = root / "experiments" / "adaption" / args.dataset_id
    manifest_path = experiment_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"missing manifest for {args.dataset_id}")
    manifest = json.loads(manifest_path.read_text())
    raw_path = root / str(manifest.get("artifacts", {}).get("raw_jsonl", ""))
    if not raw_path.is_file():
        raise FileNotFoundError("manifest raw_jsonl artifact is missing")
    if _sha256(raw_path) != manifest.get("artifact_sha256"):
        raise ValueError("raw Adaption artifact fingerprint mismatch")

    accepted, rejected = _load_cases(raw_path)
    rejected_path = experiment_dir / "rejected_rows.json"
    rejected_path.write_text(json.dumps(rejected, indent=2, sort_keys=True) + "\n")
    manifest["validation_attempt"] = {
        "raw_rows": len(accepted) + len(rejected),
        "accepted_rows": len(accepted),
        "rejected_rows": len(rejected),
        "status": "insufficient_valid_rows" if len(accepted) < 10 else "passed_minimum_count",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    if len(accepted) < 10:
        raise ValueError(f"only {len(accepted)} valid synthetic cases; at least 10 required")
    for target in TARGETS:
        if len({case[target] for case in accepted}) < 2:
            raise ValueError(f"valid cases do not contain both classes for {target}")
    artifact_dir = raw_path.parent
    validated_path = artifact_dir / "validated_cases.jsonl"
    validated_path.write_text("".join(json.dumps(case, sort_keys=True) + "\n" for case in accepted))

    truth = pd.read_parquet(root / "datasets" / "processed" / "calibration_truth.parquet")
    checkpoints = pd.read_parquet(root / "datasets" / "processed" / "checkpoints.parquet")
    cutoffs = sorted(
        checkpoints.loc[checkpoints["scenario_id"].eq("CAL01"), "cutoff_step"].astype(int).tolist()
    )
    official = _attach_truth(build_feature_frame(root, "CAL01", cutoffs), truth)
    synthetic = _synthetic_frame(accepted)
    augmented = pd.concat(
        [official, _align_synthetic_frame(synthetic, official.columns)],
        ignore_index=True,
    )
    baseline_evaluation = json.loads((root / "evaluation" / "model_evaluation.json").read_text())
    bundle, _ = load_trusted_bundle(root)

    report: dict[str, Any] = {
        "protocol": {
            "official_training_scenario": "CAL01",
            "synthetic_source": "Adaption Invent; no official data uploaded",
            "synthetic_training_cutoff": 0,
            "development_cutoffs": [30, 42, 54],
            "checkpoint_66_status": "previously_inspected_not_independent",
            "synthetic_rows": len(synthetic),
        },
        "validation": {
            "raw_rows": len(accepted) + len(rejected),
            "accepted_rows": len(accepted),
            "rejected_rows": len(rejected),
            "acceptance_rate": len(accepted) / (len(accepted) + len(rejected)),
        },
        "targets": {},
    }
    adoption_checks: list[bool] = []
    synthetic_features = synthetic[list(FEATURES)]
    for target in TARGETS:
        started = time.perf_counter()
        assisted = evaluate_target(
            augmented,
            target,
            FEATURES,
            NUMERIC_FEATURES,
            CATEGORICAL_FEATURES,
        )
        assisted_development = _selected_metrics(assisted)
        baseline_target = baseline_evaluation["targets"][target]
        baseline_development = baseline_target["development"][baseline_target["selected_predictor"]]
        current_probability = _bundle_probability(bundle, target, synthetic_features)
        assisted_probability = assisted["deployment_calibrator"].predict(
            assisted["deployment_model"].predict_proba(synthetic_features)[:, 1]
        )
        labels = synthetic[target].to_numpy(dtype=int)
        baseline_synthetic = probability_metrics(
            labels, current_probability, float(bundle["thresholds"][target])
        )
        assisted_synthetic = probability_metrics(
            labels, assisted_probability, float(assisted["selected_threshold"])
        )
        if target == "affected_now":
            primary = "brier_score"
            development_pass = float(assisted_development[primary]) <= float(
                baseline_development[primary]
            )
        elif target == "burning_now":
            primary = "roc_auc"
            development_pass = float(assisted_development[primary]) >= float(
                baseline_development[primary]
            )
        else:
            primary = "pr_auc"
            development_pass = float(assisted_development[primary]) >= float(
                baseline_development[primary]
            )
        brier_pass = (
            float(assisted_development["brier_score"])
            <= float(baseline_development["brier_score"]) * 1.01
        )
        adoption_checks.extend([development_pass, brier_pass])
        report["targets"][target] = {
            "primary_metric": primary,
            "baseline_development": baseline_development,
            "assisted_development": assisted_development,
            "baseline_checkpoint_66": baseline_target["inspected_checkpoint_66"],
            "assisted_checkpoint_66": assisted["inspected_checkpoint_66"],
            "synthetic_stress_test": {
                "baseline": baseline_synthetic,
                "assisted": assisted_synthetic,
            },
            "assisted_selected_predictor": assisted["selected_model"],
            "development_primary_pass": development_pass,
            "development_brier_tolerance_pass": brier_pass,
            "evaluation_seconds": time.perf_counter() - started,
        }

    adopted = all(adoption_checks)
    report["decision"] = {
        "adopt_assisted_model": adopted,
        "rule": "all development primary metrics non-degrading and Brier within 1% per target",
        "selected_model": "adaption_assisted_candidate" if adopted else "phase2_extra_trees",
        "note": (
            "Candidate passed the development gate; deployment serialization remains required."
            if adopted
            else (
                "Synthetic augmentation did not pass every development gate; "
                "Phase 2 remains deployed."
            )
        ),
    }
    evaluation_path = experiment_dir / "evaluation.json"
    evaluation_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    manifest["status"] = "completed"
    manifest["rows_out"] = len(accepted)
    manifest["artifact_sha256"] = _sha256(validated_path)
    manifest["artifacts"].update(
        {
            "validated_jsonl": str(validated_path.relative_to(root)),
            "validated_jsonl_sha256": _sha256(validated_path),
            "evaluation": str(evaluation_path.relative_to(root)),
            "evaluation_sha256": _sha256(evaluation_path),
        }
    )
    manifest["metrics"] = {
        "accepted_rows": len(accepted),
        "rejected_rows": len(rejected),
        "targets": {
            target: {
                "baseline_development": report["targets"][target]["baseline_development"],
                "assisted_development": report["targets"][target]["assisted_development"],
            }
            for target in TARGETS
        },
    }
    manifest["decision"] = report["decision"]
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(
        json.dumps(
            {
                "status": "completed",
                "dataset_id": args.dataset_id,
                "accepted_rows": len(accepted),
                "rejected_rows": len(rejected),
                "decision": report["decision"],
                "evaluation": str(evaluation_path.relative_to(root)),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
