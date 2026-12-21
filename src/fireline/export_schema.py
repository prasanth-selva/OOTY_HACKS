"""Configurable submission-schema adapter for BLIND prediction exports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd


class ExportSchemaError(ValueError):
    """Raised when an export does not satisfy the configured submission schema."""


def load_submission_schema(project_root: Path) -> dict[str, Any]:
    path = Path(project_root).resolve() / "configs" / "submission_schema.json"
    if not path.is_file():
        raise FileNotFoundError("configs/submission_schema.json is missing")
    schema = json.loads(path.read_text())
    if not schema.get("probability_columns") or not schema.get("key_columns"):
        raise ExportSchemaError("submission schema must define key and probability columns")
    return schema


def adapt_export(frame: pd.DataFrame, schema: dict[str, Any]) -> pd.DataFrame:
    """Rename canonical columns to portal aliases and validate required columns."""
    aliases: dict[str, str] = schema.get("column_aliases", {})
    required = [
        name for name, spec in schema.get("columns", {}).items() if spec.get("required", True)
    ]
    missing_source = [name for name in required if name not in frame.columns]
    if missing_source:
        raise ExportSchemaError(f"export is missing required columns: {missing_source}")
    selected = frame[required].rename(columns={name: aliases.get(name, name) for name in required})
    targets = [aliases.get(name, name) for name in required]
    if len(set(targets)) != len(targets):
        raise ExportSchemaError("submission schema aliases are not unique")
    return selected


def describe_schema(schema: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": schema.get("schema_version"),
        "status": schema.get("status"),
        "description": schema.get("description"),
        "key_columns": schema.get("key_columns"),
        "probability_columns": [
            schema.get("column_aliases", {}).get(name, name)
            for name in schema.get("probability_columns", [])
        ],
        "columns": schema.get("columns"),
        "expected_rows": schema.get("expected_rows"),
        "required_scenarios": schema.get("required_scenarios"),
        "logical_constraints": schema.get("logical_constraints"),
        "column_aliases": schema.get("column_aliases"),
    }
