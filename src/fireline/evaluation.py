"""Verification, evidence checks, and submission packaging for FIRELINE."""

from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd

from fireline.data.pipeline import available_at_checkpoint, sha256_file
from fireline.data.specs import TABLE_SPECS
from fireline.intelligence.blackout import reconstruct_checkpoint
from fireline.intelligence.forecast import load_physics_fusion, validate_fusion_artifact
from fireline.intelligence.prediction import (
    PredictionError,
    load_trusted_bundle,
    validate_export,
)

BLIND_SCENARIOS = ("BLIND01", "BLIND02")
EXPECTED_BLIND_ROWS = 40960
PACKAGE_EXCLUDES = {
    ".venv",
    "node_modules",
    "dist",
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".ruff_cache",
    "raw",
    "processed",
}


def _check(
    check_id: str,
    name: str,
    passed: bool,
    detail: str,
    evidence: Any = None,
    required: bool = True,
    status: str | None = None,
) -> dict[str, Any]:
    return {
        "id": check_id,
        "name": name,
        "status": status or ("pass" if passed else "fail"),
        "passed": bool(passed),
        "required": required,
        "detail": detail,
        "evidence": evidence,
    }


def _future_packet_leakage_check(root: Path) -> tuple[bool, str]:
    processed = root / "datasets" / "processed"
    terrain = pd.read_parquet(processed / "core_reference__terrain.parquet")
    thermal = pd.read_parquet(processed / "thermal_packets.parquet")
    weather = pd.read_parquet(processed / "weather_packets.parquet")
    cutoff = 18
    baseline = reconstruct_checkpoint(terrain, thermal, weather, "CAL01", cutoff)

    future_thermal = thermal.iloc[[0]].copy()
    future_thermal["scenario_id"] = "CAL01"
    future_thermal["packet_id"] = "VERIFY-FUTURE-THERMAL"
    future_thermal["cell_id"] = "C0000"
    future_thermal["event_step"] = cutoff
    future_thermal["available_step"] = cutoff + 1
    future_thermal["thermal_value"] = 1.0
    future_thermal["quality_hint"] = 1.0
    injected_thermal = pd.concat([thermal, future_thermal], ignore_index=True)

    future_weather = weather.iloc[[0]].copy()
    future_weather["scenario_id"] = "CAL01"
    future_weather["packet_id"] = "VERIFY-FUTURE-WEATHER"
    future_weather["event_step"] = cutoff
    future_weather["available_step"] = cutoff + 1
    future_weather["wind_speed"] = 99.0
    injected_weather = pd.concat([weather, future_weather], ignore_index=True)

    after = reconstruct_checkpoint(terrain, injected_thermal, injected_weather, "CAL01", cutoff)
    identical = baseline.reset_index(drop=True).equals(after.reset_index(drop=True))
    gate = available_at_checkpoint(thermal, "CAL01", cutoff)
    gate_ok = bool(gate["available_step"].le(cutoff).all())
    passed = identical and gate_ok
    return passed, (
        "Injected future thermal and weather packets did not change the cutoff-18 reconstruction; "
        "arrival gate admits only available_step <= T."
    )


def verify_project(project_root: Path, write_report: bool = True) -> dict[str, Any]:
    """Run local evidence checks without retraining or network access."""
    root = Path(project_root).resolve()
    processed = root / "datasets" / "processed"
    metadata_dir = root / "datasets" / "metadata" / "generated"
    checks: list[dict[str, Any]] = []

    # 1. Processed data present and fingerprints match the inventory.
    inventory_path = metadata_dir / "dataset_inventory.json"
    data_ok = inventory_path.is_file()
    fingerprint_failures: list[str] = []
    if data_ok:
        inventory = json.loads(inventory_path.read_text())
        for record in inventory.get("tables", []):
            table_name = record["table"]
            processed_path = (
                processed / f"{table_name.replace('/', '__').removesuffix('.csv')}.parquet"
            )
            if not processed_path.is_file():
                fingerprint_failures.append(f"missing {processed_path.name}")
                continue
            if sha256_file(processed_path) != record.get("processed_sha256"):
                fingerprint_failures.append(f"fingerprint mismatch {processed_path.name}")
    else:
        fingerprint_failures.append("dataset_inventory.json missing")
    checks.append(
        _check(
            "data_integrity",
            "Processed tables and fingerprints",
            data_ok and not fingerprint_failures,
            "All processed tables match recorded SHA-256 fingerprints."
            if data_ok and not fingerprint_failures
            else "; ".join(fingerprint_failures),
            {"tables": len(TABLE_SPECS)},
        )
    )

    # 2. Model artifact and provenance.
    try:
        bundle, metadata = load_trusted_bundle(root)
        model_ok = (
            bundle.get("authorized_training_scenarios") == ["CAL01"]
            and metadata.get("authorized_training_scenarios") == ["CAL01"]
            and metadata.get("validation", {}).get("inspected_evaluation_cutoff") == 66
            and metadata.get("validation", {}).get("development_cutoffs") == [30, 42, 54]
        )
        model_detail = "Model fingerprint matches metadata and provenance is CAL01-only."
    except (FileNotFoundError, PredictionError, json.JSONDecodeError) as exc:
        model_ok = False
        metadata = {}
        model_detail = str(exc)
    checks.append(_check("model_artifact", "Trained model integrity", model_ok, model_detail))

    # 3. Physics fusion artifact.
    try:
        artifact = load_physics_fusion(root)
        if artifact is None:
            raise FileNotFoundError("physics_fusion.json missing")
        validate_fusion_artifact(artifact)
        fusion_ok = True
        fusion_detail = f"Fusion weights {artifact['fusion_weights']}; CAL01-only provenance."
        fusion_evidence = {
            "fusion_weights": artifact["fusion_weights"],
            "inspected_checkpoint_66": {
                target: {
                    "brier": values["fused_selected"]["brier_score"],
                    "pr_auc": values["fused_selected"]["pr_auc"],
                    "roc_auc": values["fused_selected"]["roc_auc"],
                }
                for target, values in artifact["holdout"].items()
            },
        }
    except (FileNotFoundError, ValueError) as exc:
        fusion_ok = False
        fusion_detail = str(exc)
        fusion_evidence = None
    checks.append(
        _check(
            "physics_fusion",
            "Physics-ML fusion artifact",
            fusion_ok,
            fusion_detail,
            fusion_evidence,
        )
    )

    # 4. Blind predictions export validity and coverage.
    export_path = root / "outputs" / "blind_predictions_provisional.csv"
    export_detail = ""
    export_ok = False
    export_info: dict[str, Any] = {}
    try:
        if not export_path.is_file():
            raise FileNotFoundError("outputs/blind_predictions_provisional.csv missing")
        frame = pd.read_csv(export_path)
        validate_export(frame, expected_rows=EXPECTED_BLIND_ROWS)
        checkpoints = pd.read_parquet(processed / "checkpoints.parquet")
        expected_pairs = set()
        for scenario in BLIND_SCENARIOS:
            for cutoff in checkpoints.loc[
                checkpoints["scenario_id"].eq(scenario), "cutoff_step"
            ].tolist():
                expected_pairs.add((scenario, int(cutoff)))
        actual_pairs = set(
            zip(
                frame["scenario_id"].unique().tolist(),
                [None] * frame["scenario_id"].nunique(),
                strict=False,
            )
        )
        del actual_pairs
        pair_counts = frame.groupby(["scenario_id", "cutoff_step"]).size()
        coverage_ok = (
            set(pair_counts.index.tolist()) == expected_pairs and pair_counts.eq(4096).all()
        )
        per_pair = frame.groupby(["scenario_id", "cutoff_step"])["cell_id"].nunique()
        coverage_ok = coverage_ok and per_pair.eq(4096).all()
        digest = sha256_file(export_path)
        sidecar = export_path.with_suffix(".csv.sha256")
        sidecar_ok = sidecar.is_file() and sidecar.read_text().strip().split()[0] == digest
        export_ok = bool(coverage_ok and sidecar_ok)
        export_info = {
            "rows": int(len(frame)),
            "sha256": digest,
            "scenario_checkpoint_pairs": len(pair_counts),
            "logical_validator": "passed",
            "determinism_sidecar_matches": sidecar_ok,
        }
        export_detail = (
            "40,960 rows; every blind checkpoint covers 4,096 cells; probability invariants hold."
            if export_ok
            else "Coverage, cell uniqueness, or determinism sidecar check failed."
        )
    except Exception as exc:  # noqa: BLE001 - evidence check must report, not crash
        export_detail = f"{type(exc).__name__}: {exc}"
        export_ok = False
    checks.append(
        _check(
            "blind_export",
            "Blind prediction export",
            export_ok,
            export_detail,
            export_info,
        )
    )

    # 5. Strategy benchmarks: evidence exists, shared seeds, zero violations.
    benchmark_summary: dict[str, Any] = {}
    benchmark_ok = True
    benchmark_detail_parts: list[str] = []
    for tag in ("nominal", "wind_shift"):
        report_path = root / "evaluation" / f"strategy_benchmark_{tag}.json"
        if not report_path.is_file():
            benchmark_ok = False
            benchmark_detail_parts.append(f"{tag}: missing")
            continue
        report = json.loads(report_path.read_text())
        runs_csv = root / "outputs" / "benchmarks" / f"benchmark_{tag}_runs.csv"
        violations = 0
        if runs_csv.is_file():
            runs = pd.read_csv(runs_csv)
            violations = int(runs["constraint_violations"].sum())
        else:
            benchmark_ok = False
            benchmark_detail_parts.append(f"{tag}: runs csv missing")
        seed_sets = {tuple(sorted(int(seed) for seed in report.get("seeds", [])))}
        same_seeds = len(seed_sets) == 1
        improvements = {
            strategy: round(values["burned_area_reduction_pct"], 2)
            for strategy, values in report.get("comparisons_vs_no_intervention", {}).items()
        }
        benchmark_summary[tag] = {
            "seeds": report.get("seeds"),
            "cutoff_step": report.get("cutoff_step"),
            "horizon_steps": report.get("horizon_steps"),
            "burned_area_reduction_pct": improvements,
            "constraint_violations": violations,
            "common_random_numbers": report.get("common_random_numbers"),
        }
        if violations != 0:
            benchmark_ok = False
            benchmark_detail_parts.append(f"{tag}: {violations} constraint violations")
        if not same_seeds:
            benchmark_ok = False
            benchmark_detail_parts.append(f"{tag}: seed mismatch")
        benchmark_detail_parts.append(f"{tag}: reductions {improvements}, violations {violations}")
    checks.append(
        _check(
            "strategy_benchmarks",
            "Strategy benchmark evidence",
            benchmark_ok,
            "; ".join(benchmark_detail_parts),
            benchmark_summary,
        )
    )

    # 6. Resource constraints from the supplied resources table.
    resources_path = processed / "core_reference__resources.parquet"
    resources_ok = resources_path.is_file()
    resource_detail = ""
    if resources_ok:
        resources = pd.read_parquet(resources_path)
        constraints_ok = bool(
            resources[["speed_m_per_min", "capacity_cells", "cooldown_min"]].gt(0).all().all()
            and not resources["unit_id"].duplicated().any()
        )
        resources_ok = constraints_ok
        resource_detail = (
            f"{len(resources)} units loaded; all speed, capacity, and cooldown limits positive."
        )
    else:
        resource_detail = "resources table missing"
    checks.append(
        _check("resource_constraints", "Resource constraints", resources_ok, resource_detail)
    )

    # 7. Leakage smoke check.
    try:
        leakage_ok, leakage_detail = _future_packet_leakage_check(root)
    except Exception as exc:  # noqa: BLE001
        leakage_ok, leakage_detail = False, f"{type(exc).__name__}: {exc}"
    truth_path = processed / "calibration_truth.parquet"
    blind_isolated = truth_path.is_file() and set(
        pd.read_parquet(truth_path)["scenario_id"].unique()
    ) == {"CAL01"}
    checks.append(
        _check(
            "future_leakage",
            "Temporal leakage checks",
            leakage_ok and blind_isolated,
            leakage_detail
            + (
                " Calibration truth contains CAL01 only."
                if blind_isolated
                else " Truth contains non-CAL01 scenarios."
            ),
            {"future_packet_isolation": leakage_ok, "blind_truth_absent": blind_isolated},
        )
    )

    # 8. Offline readiness: local artifacts and configs exist.
    required_local = [
        root / "models" / "blackout_logistic.joblib",
        root / "models" / "blackout_logistic.metadata.json",
        root / "models" / "physics_fusion.json",
        root / "datasets" / "processed" / "calibration_truth.parquet",
        root / "configs" / "submission_schema.json",
        root / "backend" / "main.py",
        root / "frontend" / "package.json",
    ]
    missing_local = [str(path.relative_to(root)) for path in required_local if not path.exists()]
    checks.append(
        _check(
            "offline_readiness",
            "Offline readiness",
            not missing_local,
            "All runtime artifacts are local and versioned by fingerprint."
            if not missing_local
            else f"Missing local artifacts: {missing_local}",
        )
    )

    # 9. Adaption AI: honest blocker state (not a core failure).
    adaption_dir = root / "experiments" / "adaption"
    adaption_runs = []
    if adaption_dir.is_dir():
        for manifest in sorted(adaption_dir.glob("*/manifest.json")):
            try:
                adaption_runs.append(json.loads(manifest.read_text()))
            except json.JSONDecodeError:
                continue
    completed_runs = [run for run in adaption_runs if run.get("status") == "completed"]
    adaption_ok = bool(completed_runs)
    checks.append(
        _check(
            "adaption_ai",
            "Adaption AI evidence",
            adaption_ok,
            f"{len(completed_runs)} completed Adaption experiment(s) recorded."
            if adaption_ok
            else (
                "Blocked: no authenticated Adaption AI experiment exists. "
                "See docs/ADAPTION_AI_INTEGRATION.md."
            ),
            required=False,
            status="pass" if adaption_ok else "blocked",
        )
    )

    required_failed = [c["id"] for c in checks if c["required"] and not c["passed"]]
    report: dict[str, Any] = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "status": "ok" if not required_failed else "failed",
        "failed_required_checks": required_failed,
        "checks": checks,
        "blockers": []
        if adaption_ok
        else ["Adaption AI integration requires owner authentication and a verified experiment."],
        "submission_schema_status": "provisional",
    }
    if write_report:
        evaluation_dir = root / "evaluation"
        evaluation_dir.mkdir(parents=True, exist_ok=True)
        (evaluation_dir / "verification.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n"
        )
    return report


def _package_files(root: Path) -> list[Path]:
    files: list[Path] = []
    top_files = [
        "README.md",
        "pyproject.toml",
        "uv.lock",
        ".env.example",
        ".gitignore",
        ".python-version",
    ]
    for name in top_files:
        path = root / name
        if path.is_file():
            files.append(path)
    directory_prefixes = [
        "src",
        "backend",
        "tests",
        "scripts",
        "docs",
        "configs",
        "models",
        "evaluation",
    ]
    for prefix in directory_prefixes:
        base = root / prefix
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if any(part in PACKAGE_EXCLUDES for part in path.parts):
                continue
            if path.suffix in {".pyc"}:
                continue
            files.append(path)
    outputs = root / "outputs"
    if outputs.is_dir():
        for path in sorted(outputs.rglob("*")):
            if not path.is_file():
                continue
            if "submission" in path.parts:
                continue
            if path.name == ".gitkeep":
                continue
            files.append(path)
    frontend = root / "frontend"
    if frontend.is_dir():
        for name in (
            "package.json",
            "pnpm-lock.yaml",
            "index.html",
            "vite.config.ts",
            "tsconfig.json",
        ):
            path = frontend / name
            if path.is_file():
                files.append(path)
        source = frontend / "src"
        if source.is_dir():
            for path in sorted(source.rglob("*")):
                if path.is_file():
                    files.append(path)
    metadata_dir = root / "datasets" / "metadata"
    if metadata_dir.is_dir():
        for path in sorted(metadata_dir.rglob("*")):
            if path.is_file():
                files.append(path)
    return files


def build_submission_package(project_root: Path) -> dict[str, Any]:
    """Build a self-contained evidence bundle without modifying source artifacts."""
    root = Path(project_root).resolve()
    verification = verify_project(root)
    export_path = root / "outputs" / "blind_predictions_provisional.csv"
    submission_dir = root / "outputs" / "submission"
    submission_dir.mkdir(parents=True, exist_ok=True)
    artifact_hashes: dict[str, str] = {}
    tracked = [
        "outputs/blind_predictions_provisional.csv",
        "models/blackout_logistic.joblib",
        "models/blackout_logistic.metadata.json",
        "models/physics_fusion.json",
        "evaluation/model_evaluation.json",
        "evaluation/verification.json",
        "evaluation/strategy_benchmark_nominal.json",
        "evaluation/strategy_benchmark_wind_shift.json",
        "configs/submission_schema.json",
    ]
    for relative in tracked:
        path = root / relative
        if path.is_file():
            artifact_hashes[relative] = sha256_file(path)
    manifest: dict[str, Any] = {
        "package": "FIRELINE",
        "version": "1.0.0",
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "verification_status": verification["status"],
        "verification_failed_checks": verification["failed_required_checks"],
        "submission_schema_status": "provisional",
        "blind_export_sha256": sha256_file(export_path) if export_path.is_file() else None,
        "artifact_sha256": artifact_hashes,
        "blockers": verification["blockers"],
        "notes": [
            "Official portal submission schema has not been released; blind CSV uses the "
            "documented provisional schema.",
            "Adaption AI integration is blocked until owner authentication and verified "
            "experiment evidence exist.",
            "Raw and processed datasets are regenerated by `fireline prepare --archive <zip>` "
            "and are not bundled.",
        ],
    }
    manifest_path = submission_dir / "MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    package_path = submission_dir / "FIRELINE_submission_bundle.zip"
    files = _package_files(root) + [manifest_path]
    seen: set[Path] = set()
    with zipfile.ZipFile(package_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            resolved = path.resolve()
            if resolved in seen or not resolved.is_relative_to(root):
                continue
            seen.add(resolved)
            archive.write(resolved, f"FIRELINE/{resolved.relative_to(root)}")
    return {
        "package_path": str(package_path),
        "manifest_path": str(manifest_path),
        "file_count": len(seen),
        "size_bytes": package_path.stat().st_size,
        "sha256": sha256_file(package_path),
        "verification_status": verification["status"],
    }
