#!/usr/bin/env python3
"""Run a read-only Adaption authentication/capability probe and store sanitized evidence."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from adaption import Adaption
from dotenv import load_dotenv


def _as_dict(value: Any) -> dict[str, Any]:
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return dict(value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.project_root.resolve()
    load_dotenv(root / ".env", override=False)
    destination = root / "experiments" / "adaption" / "connection.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "sdk_version": importlib.metadata.version("adaption"),
        "credential_loaded": bool(os.environ.get("ADAPTION_API_KEY", "").strip()),
        "authentication": "blocked",
        "sanitized_error": None,
        "capabilities": {
            "dataset_list": "unverified",
            "invent_estimate": "unverified",
            "invent_execute": "unverified",
            "adaptive_data": "documented_unverified",
            "autoscientist": "documented_unverified",
            "mcp_oauth": "documented_unverified",
        },
    }
    try:
        client = Adaption()
        client.datasets.list(limit=1)
        estimate = _as_dict(
            client.datasets.invent(
                dataset_prompt="Estimate a ten-row synthetic wildfire classification dataset.",
                rows=10,
                training_type="instruction_dataset",
                estimate=True,
            )
        )
        payload["authentication"] = "authenticated"
        payload["capabilities"]["dataset_list"] = "verified"
        payload["capabilities"]["invent_estimate"] = "verified"
        payload["available_credits"] = estimate.get("available_credits")
        payload["estimated_pilot_credits"] = estimate.get(
            "estimated_credits", estimate.get("estimated_credits_consumed")
        )
    except Exception as exc:  # provider errors are deliberately sanitized
        payload["sanitized_error"] = {
            "type": type(exc).__name__,
            "http_status": getattr(exc, "status_code", None),
            "message": str(exc).split("Request ID:")[0].strip()[:300],
        }
    destination.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload["authentication"] == "authenticated" else 1


if __name__ == "__main__":
    sys.exit(main())
