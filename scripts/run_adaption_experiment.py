#!/usr/bin/env python3
"""Run one bounded, estimate-first Adaption Invent pilot for FIRELINE.

No official competition dataset is uploaded. The prompt contains only public problem
constraints and asks Adaption to invent synthetic sensor-blackout stress cases.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from adaption import Adaption
from dotenv import load_dotenv

DATASET_PROMPT = """Create synthetic wildfire sensor-blackout classification cases for an
abstract 64 by 64 grid with 100 metre cells and 10 minute steps. Do not reproduce or infer any
private, competition, calibration, or blind dataset. Cover delayed observations, missing sensor
coverage, conflicting thermal sources, wind shifts, slopes, fuel continuity, and moisture
gradients. Each completion must contain only one valid compact JSON object with these fields:
case_id (string), thermal_current, thermal_peak, observation_age_steps, source_count,
sensor_reliability, sensor_conflict, observation_confidence, sensor_coverage, state_confidence,
uncertainty, wind_speed_ms, wind_from_sin, wind_from_cos, radial_speed_cells_per_step,
active_density_r2, affected_density_r2, coverage_density_r2, distance_to_active_evidence,
wind_aligned_active, wind_cross_active, outward_slope, fuel_continuity_r2, moisture_mean_r2,
outward_moisture_gradient, land_cover (forest, shrub, grass, or rock), burning_now,
affected_now, new_affected_3, new_affected_6, and rationale. The normalized features
thermal_current, thermal_peak, sensor_reliability, sensor_conflict, observation_confidence,
sensor_coverage, state_confidence, uncertainty, active_density_r2, affected_density_r2,
coverage_density_r2, wind_aligned_active, wind_cross_active, fuel_continuity_r2, and
moisture_mean_r2 must each be between 0 and 1. observation_age_steps must be 0 through 100;
source_count 0 through 16; wind_speed_ms 0 through 60; wind_from_sin and wind_from_cos -1
through 1; radial_speed_cells_per_step 0 through 8; distance_to_active_evidence 0 through 100;
outward_slope and outward_moisture_gradient -5 through 5. Labels must be integers 0 or 1;
burning_now cannot exceed affected_now;
new_affected_3 cannot exceed new_affected_6; an already affected case must have both new-spread
labels equal to zero. Use physically varied but plausible cases, including difficult low-coverage
and high-conflict examples. Never mention CAL01, BLIND01, BLIND02, or hidden outcomes."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _as_dict(value: Any) -> dict[str, Any]:
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return dict(value)


def _number(payload: dict[str, Any], *names: str) -> float | None:
    for name in names:
        value = payload.get(name)
        if value is not None:
            return float(value)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--rows", type=int, default=100)
    parser.add_argument("--max-credits", type=float, default=125.0)
    parser.add_argument(
        "--execute",
        action="store_true",
        help="launch the pilot after the free estimate passes the credit cap",
    )
    args = parser.parse_args()
    if not 10 <= args.rows <= 250:
        parser.error("--rows must be between 10 and 250 for the bounded pilot")
    if args.max_credits <= 0:
        parser.error("--max-credits must be positive")

    root = args.project_root.resolve()
    load_dotenv(root / ".env", override=False)
    if not os.environ.get("ADAPTION_API_KEY", "").strip():
        print(json.dumps({"status": "blocked", "reason": "ADAPTION_API_KEY is not loaded"}))
        return 2

    client = Adaption()
    request = {
        "dataset_prompt": DATASET_PROMPT,
        "rows": args.rows,
        "training_type": "instruction_dataset",
    }
    estimate = _as_dict(client.datasets.invent(**request, estimate=True))
    estimated = _number(estimate, "estimated_credits", "estimated_credits_consumed")
    available_before = _number(estimate, "available_credits")
    safe_estimate = {
        "estimated_credits": estimated,
        "available_credits": available_before,
        "rows": args.rows,
        "status": "estimated",
    }
    print(json.dumps(safe_estimate, indent=2, sort_keys=True))
    if not args.execute:
        return 0
    if estimated is None:
        raise RuntimeError("Adaption estimate did not report estimated credits")
    if estimated > args.max_credits:
        raise RuntimeError(
            f"estimated cost {estimated:g} exceeds pilot cap {args.max_credits:g} credits"
        )
    if available_before is not None and estimated > available_before:
        raise RuntimeError("estimated cost exceeds the reported available credit balance")

    request_hash = hashlib.sha256(json.dumps(request, sort_keys=True).encode("utf-8")).hexdigest()
    created = datetime.now(UTC).isoformat()
    launched = client.datasets.invent(
        **request,
        name="FIRELINE synthetic blackout pilot",
        idempotency_key=f"fireline-phase3-{request_hash[:32]}",
    )
    launched_payload = _as_dict(launched)
    dataset_id = str(launched_payload.get("id") or launched_payload.get("dataset_id"))
    if not dataset_id or dataset_id == "None":
        raise RuntimeError("Adaption did not return a dataset identifier")

    experiment_dir = root / "experiments" / "adaption" / dataset_id
    artifact_dir = root / "datasets" / "synthetic" / "adaption" / dataset_id
    experiment_dir.mkdir(parents=True, exist_ok=True)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = experiment_dir / "manifest.json"
    manifest: dict[str, Any] = {
        "manifest_version": 1,
        "run_id": dataset_id,
        "dataset_id": dataset_id,
        "operation": "invent_dataset",
        "status": "running",
        "created_at_utc": created,
        "sdk_version": "0.21.0",
        "authorized_scenarios": [],
        "official_data_uploaded": False,
        "rows_in": 0,
        "rows_requested": args.rows,
        "rows_out": 0,
        "artifact_sha256": None,
        "blind_outcomes_excluded": True,
        "future_packets_excluded": True,
        "request_sha256": request_hash,
        "configuration": {
            "training_type": "instruction_dataset",
            "max_credits": args.max_credits,
            "idempotency_key_sha256": hashlib.sha256(
                f"fireline-phase3-{request_hash[:32]}".encode()
            ).hexdigest(),
        },
        "credits": {
            "estimated": estimated,
            "available_before": available_before,
            "available_after": None,
            "observed_balance_delta": None,
        },
        "artifacts": {},
        "metrics": {},
        "decision": "pending_local_validation",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    try:
        completed = client.datasets.wait_for_completion(dataset_id, timeout=3600.0)
        completed_payload = _as_dict(completed)
        record = _as_dict(client.datasets.get(dataset_id))
        terminal = str(record.get("status") or completed_payload.get("status") or "unknown")
        if terminal not in {"succeeded", "ready", "completed"}:
            raise RuntimeError(f"Adaption dataset reached unexpected terminal status {terminal!r}")
        raw_path = artifact_dir / "invented_cases.jsonl"
        response = client.datasets.download(dataset_id, file_format="jsonl")
        response.write_to_file(raw_path)
        after_estimate = _as_dict(client.datasets.invent(**request, estimate=True))
        available_after = _number(after_estimate, "available_credits")
        balance_delta = (
            max(0.0, available_before - available_after)
            if available_before is not None and available_after is not None
            else None
        )
        manifest["status"] = "generated_pending_validation"
        manifest["rows_out"] = int(record.get("row_count") or 0)
        manifest["artifact_sha256"] = _sha256(raw_path)
        manifest["credits"]["available_after"] = available_after
        manifest["credits"]["observed_balance_delta"] = balance_delta
        manifest["artifacts"] = {
            "raw_jsonl": str(raw_path.relative_to(root)),
            "raw_jsonl_sha256": _sha256(raw_path),
        }
        manifest["provider_status"] = terminal
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    except Exception as exc:
        manifest["status"] = "failed"
        manifest["error"] = {"type": type(exc).__name__, "message": str(exc)[:1000]}
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        raise

    print(
        json.dumps(
            {
                "status": manifest["status"],
                "dataset_id": dataset_id,
                "rows_out": manifest["rows_out"],
                "credits": manifest["credits"],
                "manifest": str(manifest_path.relative_to(root)),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
