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
import sys
from pathlib import Path
from typing import Any


def preflight(root: Path) -> dict[str, Any]:
    from fireline.adaption_evidence import status_payload

    payload = status_payload(root)
    payload.pop("runs", None)
    payload["evidence_directory"] = "experiments/adaption/<run-id>/manifest.json"
    payload["documentation"] = payload.pop("document")
    return payload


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
