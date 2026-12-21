#!/usr/bin/env python3
"""Honest Adaption AI preflight and evidence check.

This script never fabricates runs, metrics, identifiers, or credit usage.
It checks whether owner authentication is present and validates recorded
experiment manifests under experiments/adaption/.

Exit codes:
  0  preflight finished (status may still be "blocked")
  1  --require-completed was given and no completed experiment evidence exists
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

REQUIRED_MANIFEST_FIELDS = (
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


def _load_runs(root: Path) -> tuple[list[dict[str, Any]], list[str]]:
    runs: list[dict[str, Any]] = []
    problems: list[str] = []
    directory = root / "experiments" / "adaption"
    if not directory.is_dir():
        return runs, problems
    for manifest in sorted(directory.glob("*/manifest.json")):
        try:
            payload = json.loads(manifest.read_text())
        except json.JSONDecodeError as exc:
            problems.append(f"{manifest}: invalid JSON ({exc})")
            continue
        missing = [field for field in REQUIRED_MANIFEST_FIELDS if field not in payload]
        if missing:
            problems.append(f"{manifest}: missing fields {missing}")
        runs.append(payload)
    return runs, problems


def preflight(root: Path) -> dict[str, Any]:
    import importlib.util

    runs, problems = _load_runs(root)
    completed = [run for run in runs if run.get("status") == "completed" and run.get("run_id")]
    api_key = bool(os.environ.get("ADAPTION_API_KEY", "").strip())
    sdk = importlib.util.find_spec("adaption") is not None
    if completed and not problems:
        status = "completed"
        reason = f"{len(completed)} validated Adaption experiment manifest(s) recorded."
    elif completed:
        status = "recorded_with_issues"
        reason = "Completed manifests exist but validation found problems: " + "; ".join(problems)
    else:
        status = "blocked"
        reason = (
            "No completed Adaption AI experiment exists. Owner authentication "
            "(ADAPTION_API_KEY or official sign-in) and a verified operation are required."
        )
    return {
        "status": status,
        "reason": reason,
        "api_key_configured": api_key,
        "sdk_installed": sdk,
        "recorded_experiments": len(runs),
        "completed_experiments": len(completed),
        "manifest_problems": problems,
        "offline_core_unaffected": True,
        "evidence_directory": "experiments/adaption/<run-id>/manifest.json",
        "documentation": "docs/ADAPTION_AI_INTEGRATION.md",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--require-completed",
        action="store_true",
        help="exit 1 unless validated completed experiment evidence exists",
    )
    args = parser.parse_args()
    root = args.project_root.resolve()
    payload = preflight(root)
    print(json.dumps(payload, indent=2, sort_keys=True))
    if args.require_completed and payload["status"] != "completed":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
