"""Local, offline validation for redacted Adaption experiment evidence."""

from __future__ import annotations

import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

REQUIRED_FIELDS = (
    "run_id",
    "operation",
    "status",
    "created_at_utc",
    "dataset_id",
    "authorized_scenarios",
    "rows_in",
    "rows_out",
    "artifact_sha256",
    "blind_outcomes_excluded",
    "future_packets_excluded",
)


def load_local_environment(root: Path) -> bool:
    """Load the ignored local environment without overriding an existing process value."""
    load_dotenv(Path(root).resolve() / ".env", override=False)
    return bool(os.environ.get("ADAPTION_API_KEY", "").strip())


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _artifact(root: Path, relative: Any) -> Path | None:
    if not isinstance(relative, str) or not relative:
        return None
    path = (root / relative).resolve()
    return path if path.is_relative_to(root) else None


def validate_manifest(root: Path, manifest_path: Path) -> tuple[dict[str, Any], list[str]]:
    problems: list[str] = []
    try:
        payload = json.loads(manifest_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return {}, [f"{manifest_path}: invalid JSON ({type(exc).__name__})"]
    missing = [field for field in REQUIRED_FIELDS if field not in payload]
    if missing:
        problems.append(f"{manifest_path}: missing fields {missing}")
    if payload.get("blind_outcomes_excluded") is not True:
        problems.append(f"{manifest_path}: blind outcomes are not explicitly excluded")
    if payload.get("future_packets_excluded") is not True:
        problems.append(f"{manifest_path}: future packets are not explicitly excluded")
    authorized = payload.get("authorized_scenarios")
    if not isinstance(authorized, list) or not set(authorized).issubset({"CAL01"}):
        problems.append(f"{manifest_path}: unauthorized scenario provenance")
    if payload.get("official_data_uploaded") not in (False, None):
        problems.append(f"{manifest_path}: official competition data upload recorded")
    if payload.get("status") == "completed":
        artifacts = payload.get("artifacts")
        if not isinstance(artifacts, dict):
            problems.append(f"{manifest_path}: completed run has no artifact map")
        else:
            for path_key, hash_key in (
                ("validated_jsonl", "validated_jsonl_sha256"),
                ("evaluation", "evaluation_sha256"),
            ):
                artifact = _artifact(root, artifacts.get(path_key))
                expected = artifacts.get(hash_key)
                if artifact is None or not artifact.is_file():
                    problems.append(f"{manifest_path}: missing {path_key} artifact")
                elif not isinstance(expected, str) or sha256_file(artifact) != expected:
                    problems.append(f"{manifest_path}: {path_key} fingerprint mismatch")
        if not isinstance(payload.get("metrics"), dict) or not payload["metrics"]:
            problems.append(f"{manifest_path}: completed run has no scientific metrics")
        if not isinstance(payload.get("credits"), dict):
            problems.append(f"{manifest_path}: completed run has no credit evidence")
    return payload, problems


def load_runs(root: Path) -> tuple[list[dict[str, Any]], list[str]]:
    root = Path(root).resolve()
    directory = root / "experiments" / "adaption"
    runs: list[dict[str, Any]] = []
    problems: list[str] = []
    if not directory.is_dir():
        return runs, problems
    for manifest in sorted(directory.glob("*/manifest.json")):
        payload, manifest_problems = validate_manifest(root, manifest)
        if payload:
            runs.append(payload)
        problems.extend(manifest_problems)
    return runs, problems


def status_payload(root: Path) -> dict[str, Any]:
    root = Path(root).resolve()
    key_configured = load_local_environment(root)
    runs, problems = load_runs(root)
    completed = [run for run in runs if run.get("status") == "completed"]
    connection_path = root / "experiments" / "adaption" / "connection.json"
    try:
        connection = json.loads(connection_path.read_text()) if connection_path.is_file() else {}
    except (OSError, json.JSONDecodeError):
        connection = {}
    authenticated = connection.get("authentication") == "authenticated"
    status = (
        "completed"
        if completed and not problems
        else "authenticated_pending_validation"
        if authenticated
        else "configured_unverified"
        if key_configured
        else "blocked"
    )
    sdk_version = None
    if importlib.util.find_spec("adaption") is not None:
        try:
            sdk_version = importlib.metadata.version("adaption")
        except importlib.metadata.PackageNotFoundError:
            pass
    available_credits = connection.get("available_credits")
    generated = [run for run in runs if run.get("provider_status") == "succeeded"]
    capabilities = dict(connection.get("capabilities", {}))
    if generated:
        capabilities["invent_execute"] = "verified"
    if completed:
        capabilities["local_artifact_validation"] = "verified"
    return {
        "status": status,
        "api_key_configured": key_configured,
        "sdk_installed": importlib.util.find_spec("adaption") is not None,
        "sdk_version": sdk_version,
        "authentication": connection.get("authentication", "unverified"),
        "connection_checked_at_utc": connection.get("checked_at_utc"),
        "sanitized_error": connection.get("sanitized_error"),
        "available_credits": available_credits,
        "capabilities": capabilities,
        "recorded_experiments": len(runs),
        "generated_experiments": len(generated),
        "completed_experiments": len(completed) if not problems else 0,
        "manifest_problems": problems,
        "runs": runs,
        "reason": (
            None if status == "completed" else
            "Authentication is verified; generated artifacts still require local validation."
            if authenticated else
            "Owner authentication must be verified before an online experiment can run."
        ),
        "document": "docs/ADAPTION_AI_INTEGRATION.md",
        "offline_core_unaffected": True,
    }
