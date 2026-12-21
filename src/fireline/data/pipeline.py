"""Reproducible preprocessing for the official FIRELINE/BLACKOUT dataset."""

from __future__ import annotations

import hashlib
import json
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pandas.api.types import is_integer_dtype, is_numeric_dtype

from fireline.data.safe_zip import extract_validated, validate_members
from fireline.data.specs import TABLE_SPECS, TableSpec

SENTINEL = -999.0


class SchemaError(ValueError):
    """Raised when supplied data does not match the authoritative discovered schema."""


@dataclass(frozen=True)
class PreparationResult:
    archive_sha256: str
    processed_tables: dict[str, str]
    report_paths: dict[str, str]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def available_at_checkpoint(
    packets: pd.DataFrame, scenario_id: str, cutoff_step: int
) -> pd.DataFrame:
    """Return a defensive copy of only packets knowable at a checkpoint.

    Filtering on arrival time happens before any aggregation or feature calculation. Event time is
    intentionally not used as the availability gate.
    """
    if cutoff_step < 0:
        raise ValueError("cutoff_step must be non-negative")
    required = {"scenario_id", "available_step", "event_step"}
    if not required.issubset(packets.columns):
        raise SchemaError(f"packet table missing {sorted(required - set(packets.columns))}")
    mask = packets["scenario_id"].eq(scenario_id) & packets["available_step"].le(cutoff_step)
    return packets.loc[mask].copy()


def _validate_schema(frame: pd.DataFrame, name: str, spec: TableSpec) -> None:
    if tuple(frame.columns) != spec.columns:
        raise SchemaError(
            f"{name}: expected columns {list(spec.columns)}, got {list(frame.columns)}"
        )
    for column in spec.required_integer:
        if not is_integer_dtype(frame[column]):
            raise SchemaError(f"{name}.{column} must be an integer column")
    for column in spec.required_numeric:
        if not is_numeric_dtype(frame[column]):
            raise SchemaError(f"{name}.{column} must be numeric")


def _replace_sentinel(frame: pd.DataFrame, columns: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for column in columns:
        count = int(frame[column].eq(SENTINEL).sum())
        counts[column] = count
        frame.loc[frame[column].eq(SENTINEL), column] = np.nan
    return counts


def _invalidate_range(frame: pd.DataFrame, column: str, minimum: float, maximum: float) -> int:
    invalid = frame[column].notna() & ~frame[column].between(minimum, maximum)
    count = int(invalid.sum())
    frame.loc[invalid, column] = np.nan
    return count


def _normalize(name: str, raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    frame = raw.drop_duplicates(keep="first").reset_index(drop=True).copy()
    evidence: dict[str, Any] = {
        "raw_rows": len(raw),
        "exact_duplicates_removed": int(raw.duplicated().sum()),
        "sentinels_replaced": {},
        "invalid_values_replaced": {},
    }
    if name == "core_reference/terrain.csv":
        _require_values(name, frame, "elevation_unit", {"m", "ft"})
        evidence["sentinels_replaced"] = _replace_sentinel(frame, ["fuel_density"])
        feet = frame["elevation_unit"].eq("ft")
        evidence["feet_converted_to_metres"] = int(feet.sum())
        frame.loc[feet, "elevation"] /= 3.28084
        frame.loc[feet, "elevation_unit"] = "m"
        evidence["invalid_values_replaced"] = {
            "fuel_density": _invalidate_range(frame, "fuel_density", 0.0, 1.0),
            "fuel_moisture": _invalidate_range(frame, "fuel_moisture", 0.0, 1.0),
        }
    elif name in {"core_reference/weather.csv", "weather_packets.csv"}:
        _require_values(name, frame, "speed_unit", {"m/s", "km/h"})
        columns = ["wind_speed", "wind_from_deg", "temp_c", "humidity_pct"]
        evidence["sentinels_replaced"] = _replace_sentinel(frame, columns)
        kmh = frame["speed_unit"].eq("km/h")
        evidence["kmh_converted_to_ms"] = int(kmh.sum())
        frame.loc[kmh, "wind_speed"] /= 3.6
        frame.loc[kmh, "speed_unit"] = "m/s"
        valid_angle = frame["wind_from_deg"].notna()
        evidence["wind_angles_wrapped"] = int(
            (valid_angle & ~frame["wind_from_deg"].between(0, 360, inclusive="left")).sum()
        )
        frame.loc[valid_angle, "wind_from_deg"] %= 360.0
        evidence["invalid_values_replaced"] = {
            "wind_speed": _invalidate_range(frame, "wind_speed", 0.0, 100.0),
            "temp_c": _invalidate_range(frame, "temp_c", -80.0, 60.0),
            "humidity_pct": _invalidate_range(frame, "humidity_pct", 0.0, 100.0),
        }
    elif name == "thermal_packets.csv":
        _require_values(name, frame, "thermal_unit", {"fraction", "pct"})
        evidence["sentinels_replaced"] = _replace_sentinel(frame, ["thermal_value"])
        percent = frame["thermal_unit"].eq("pct")
        evidence["percent_converted_to_fraction"] = int(percent.sum())
        frame.loc[percent, "thermal_value"] /= 100.0
        frame.loc[percent, "thermal_unit"] = "fraction"
        evidence["invalid_values_replaced"] = {
            "thermal_value": _invalidate_range(frame, "thermal_value", 0.0, 1.0),
            "quality_hint": _invalidate_range(frame, "quality_hint", 0.0, 1.0),
        }
    elif name == "core_reference/historical_transitions.csv":
        evidence["invalid_values_replaced"] = {
            "fuel_density": _invalidate_range(frame, "fuel_density", 0.0, 1.0),
            "moisture": _invalidate_range(frame, "moisture", 0.0, 1.0),
        }
    evidence["processed_rows"] = len(frame)
    return frame, evidence


def _require_values(table_name: str, frame: pd.DataFrame, column: str, allowed: set[str]) -> None:
    actual = set(frame[column].dropna().astype(str))
    unexpected = actual - allowed
    if unexpected:
        raise SchemaError(f"{table_name}.{column} has unsupported values: {sorted(unexpected)}")


def _validate_processed(name: str, frame: pd.DataFrame, spec: TableSpec) -> None:
    if spec.unique_key and frame[list(spec.unique_key)].isna().any().any():
        raise SchemaError(f"{name}: null value in key {list(spec.unique_key)}")
    if spec.unique_key and frame.duplicated(list(spec.unique_key)).any():
        raise SchemaError(f"{name}: duplicate key remains for {list(spec.unique_key)}")
    if name == "core_reference/terrain.csv":
        if len(frame) != 4096 or frame["cell_id"].nunique() != 4096:
            raise SchemaError("terrain must contain exactly 4,096 unique cells")
        numeric_id = frame["cell_id"].str.removeprefix("C").astype(int)
        expected_id = (frame["y_m"] // 100) * 64 + frame["x_m"] // 100
        if not numeric_id.eq(expected_id).all():
            raise SchemaError("terrain cell IDs do not match y-major 64x64 coordinates")
        if not frame["x_m"].between(0, 6300).all() or not frame["y_m"].between(0, 6300).all():
            raise SchemaError("terrain coordinates are outside the official grid")
        if frame["x_m"].mod(100).ne(0).any() or frame["y_m"].mod(100).ne(0).any():
            raise SchemaError("terrain coordinates must align to the 100 metre grid")
    if {"event_step", "available_step"}.issubset(frame.columns):
        if frame["available_step"].lt(frame["event_step"]).any():
            raise SchemaError(f"{name}: available_step precedes event_step")
    numeric = frame.select_dtypes(include="number").to_numpy(dtype=float)
    if np.isinf(numeric).any():
        raise SchemaError(f"{name}: non-finite numeric value")


def _validate_relations(tables: dict[str, pd.DataFrame]) -> None:
    """Validate scenario isolation and foreign-key-like competition invariants."""
    transitions = tables["core_reference/historical_transitions.csv"]
    if not transitions["ignited_next_step"].isin([0, 1]).all():
        raise SchemaError("historical transition targets must be binary")

    catalog = tables["scenario_catalog.csv"]
    scenarios = set(catalog["scenario_id"])
    calibration = set(catalog.loc[catalog["split"].eq("calibration"), "scenario_id"])
    blind = set(catalog.loc[catalog["split"].eq("blind"), "scenario_id"])
    if not calibration or not blind or calibration & blind:
        raise SchemaError("scenario catalog must define disjoint calibration and blind splits")

    checkpoints = tables["checkpoints.csv"]
    if set(checkpoints["scenario_id"]) != scenarios:
        raise SchemaError("checkpoint scenarios do not match the scenario catalog")
    checkpoint_counts = checkpoints.groupby("scenario_id")["cutoff_step"].nunique()
    if checkpoint_counts.nunique() != 1:
        raise SchemaError("every scenario must expose the same number of checkpoints")
    checkpoint_sets = checkpoints.groupby("scenario_id")["cutoff_step"].agg(frozenset)
    if checkpoint_sets.nunique() != 1:
        raise SchemaError("every scenario must expose the same checkpoint steps")
    if not checkpoints["cutoff_minute"].eq(checkpoints["cutoff_step"] * 10).all():
        raise SchemaError("checkpoint minutes must match the official 10-minute interval")
    if (
        not checkpoints["forecast_horizon_steps_1"].eq(3).all()
        or not checkpoints["forecast_horizon_steps_2"].eq(6).all()
    ):
        raise SchemaError("checkpoint horizons must be 3 and 6 steps")

    truth = tables["calibration_truth.csv"]
    if set(truth["scenario_id"]) != calibration:
        raise SchemaError("truth must exist only for catalogued calibration scenarios")
    truth_columns = [
        "burning_now",
        "affected_now",
        "new_affected_3",
        "new_affected_6",
        "burnable",
    ]
    if not truth[truth_columns].isin([0, 1]).all().all():
        raise SchemaError("calibration truth targets must be binary")
    if (truth["burning_now"] > truth["affected_now"]).any():
        raise SchemaError("burning_now cannot exceed affected_now")
    if (truth["new_affected_3"] > truth["new_affected_6"]).any():
        raise SchemaError("30-minute new spread cannot exceed 60-minute new spread")
    if (
        truth.loc[truth["affected_now"].eq(1), ["new_affected_3", "new_affected_6"]]
        .ne(0)
        .any()
        .any()
    ):
        raise SchemaError("already affected cells cannot be newly affected")
    target_columns = ["burning_now", "affected_now", "new_affected_3", "new_affected_6"]
    if truth.loc[truth["burnable"].eq(0), target_columns].ne(0).any().any():
        raise SchemaError("unburnable cells cannot have positive fire targets")
    ordered_truth = truth.sort_values(["scenario_id", "cell_id", "cutoff_step"])
    if (
        ordered_truth.groupby(["scenario_id", "cell_id"])["affected_now"]
        .diff()
        .dropna()
        .lt(0)
        .any()
    ):
        raise SchemaError("cumulative affected truth cannot decrease over time")
    truth_counts = truth.groupby(["scenario_id", "cutoff_step"])["cell_id"].nunique()
    if not truth_counts.eq(4096).all():
        raise SchemaError("calibration truth must cover all 4,096 cells at every checkpoint")
    expected_truth_keys = {
        (scenario_id, int(cutoff))
        for scenario_id in calibration
        for cutoff in checkpoints.loc[checkpoints["scenario_id"].eq(scenario_id), "cutoff_step"]
    }
    if set(truth_counts.index) != expected_truth_keys:
        raise SchemaError("calibration truth checkpoints do not match checkpoint definitions")

    terrain_cells = set(tables["core_reference/terrain.csv"]["cell_id"])
    if set(truth["cell_id"]) != terrain_cells:
        raise SchemaError("calibration truth cell IDs must exactly match the terrain")
    sources = set(tables["sensor_sources.csv"]["source_id"])
    thermal = tables["thermal_packets.csv"]
    weather_packets = tables["weather_packets.csv"]
    if set(thermal["scenario_id"]) != scenarios or set(weather_packets["scenario_id"]) != scenarios:
        raise SchemaError("packet scenarios do not match the scenario catalog")
    if not set(thermal["source_id"]).issubset(sources):
        raise SchemaError("thermal packets reference an unknown sensor source")
    if not set(thermal["cell_id"]).issubset(terrain_cells):
        raise SchemaError("thermal packets reference a cell outside the terrain")
    stations = set(tables["core_reference/weather.csv"]["station_id"])
    if not set(weather_packets["station_id"]).issubset(stations):
        raise SchemaError("weather packets reference an unknown station")
    reference_weather = tables["core_reference/weather.csv"]
    for label, weather_frame in (
        ("reference weather", reference_weather),
        ("weather packets", weather_packets),
    ):
        if (
            not weather_frame["x_m"].between(0, 6399).all()
            or not weather_frame["y_m"].between(0, 6399).all()
        ):
            raise SchemaError(f"{label} coordinates are outside the official grid")
        if weather_frame["x_m"].mod(100).ne(50).any() or weather_frame["y_m"].mod(100).ne(50).any():
            raise SchemaError(f"{label} coordinates must use the official 50 metre offset")
    station_positions = reference_weather.groupby("station_id")[["x_m", "y_m"]].nunique()
    if station_positions.ne(1).any().any():
        raise SchemaError("reference weather stations must have fixed coordinates")
    expected_positions = (
        reference_weather.drop_duplicates("station_id")
        .set_index("station_id")[["x_m", "y_m"]]
        .rename(columns={"x_m": "expected_x_m", "y_m": "expected_y_m"})
    )
    packet_positions = weather_packets.join(expected_positions, on="station_id")
    if (
        not packet_positions["x_m"].eq(packet_positions["expected_x_m"]).all()
        or not packet_positions["y_m"].eq(packet_positions["expected_y_m"]).all()
    ):
        raise SchemaError("weather packet coordinates do not match their station")
    resources = tables["core_reference/resources.csv"]
    if not set(resources["start_cell"]).issubset(terrain_cells):
        raise SchemaError("resource start cell is outside the terrain")
    if (resources[["speed_m_per_min", "capacity_cells", "cooldown_min"]] <= 0).any().any():
        raise SchemaError("resource speed, capacity, and cooldown must be positive")


def _quality_record(
    name: str,
    raw: pd.DataFrame,
    processed: pd.DataFrame,
    evidence: dict[str, Any],
    source_sha256: str,
    processed_sha256: str,
) -> dict[str, Any]:
    return {
        "table": name,
        "source_sha256": source_sha256,
        "processed_sha256": processed_sha256,
        "columns": list(raw.columns),
        "raw_rows": len(raw),
        "processed_rows": len(processed),
        "raw_missing": {column: int(value) for column, value in raw.isna().sum().items()},
        "processed_missing": {
            column: int(value) for column, value in processed.isna().sum().items()
        },
        **evidence,
    }


def _write_reports(
    metadata: Path,
    archive_path: Path,
    archive_hash: str,
    quality: list[dict[str, Any]],
    tables: dict[str, pd.DataFrame],
) -> dict[str, str]:
    generated = metadata / "generated"
    generated.mkdir(parents=True, exist_ok=True)
    checkpoints = tables["checkpoints.csv"]
    thermal = tables["thermal_packets.csv"]
    weather = tables["weather_packets.csv"]
    coverage: list[dict[str, Any]] = []
    for row in checkpoints.itertuples(index=False):
        coverage.append(
            {
                "scenario_id": row.scenario_id,
                "cutoff_step": int(row.cutoff_step),
                "thermal_packets_available": len(
                    available_at_checkpoint(thermal, row.scenario_id, row.cutoff_step)
                ),
                "weather_packets_available": len(
                    available_at_checkpoint(weather, row.scenario_id, row.cutoff_step)
                ),
            }
        )
    inventory = {
        "archive": archive_path.name,
        "archive_sha256": archive_hash,
        "tables": quality,
    }
    lineage = {
        "source_archive_sha256": archive_hash,
        "pipeline_version": "0.1.0",
        "policy": [
            "validate paths and exact members before reading",
            "remove exact duplicates keeping first archive order",
            "replace -999 sentinels with null",
            "normalize ft to m, km/h to m/s, pct to fraction",
            "wrap valid wind angles modulo 360",
            "replace physically invalid values with null and retain counts",
            "filter packet availability before all checkpoint aggregation",
        ],
    }
    feature_dictionary = {
        "wind_from_deg": "meteorological source direction in degrees [0, 360)",
        "wind_speed": "wind speed normalized to m/s",
        "thermal_value": "thermal intensity normalized to [0, 1]; invalid readings are null",
        "quality_hint": "source-provided hint only; not treated as calibrated reliability",
        "available_step": "packet arrival step; authoritative checkpoint availability gate",
        "event_step": "measurement step; may precede arrival",
    }
    payloads = {
        "dataset_inventory.json": inventory,
        "data_quality.json": {"tables": quality},
        "scenario_coverage.json": {"checkpoints": coverage},
        "lineage.json": lineage,
        "feature_dictionary.json": feature_dictionary,
    }
    paths: dict[str, str] = {}
    for filename, payload in payloads.items():
        path = generated / filename
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        paths[filename] = str(path)
    markdown = ["# FIRELINE Data Quality Report", "", f"Archive SHA-256: `{archive_hash}`", ""]
    for record in quality:
        markdown.extend(
            [
                f"## {record['table']}",
                "",
                f"- Raw rows: {record['raw_rows']}",
                f"- Processed rows: {record['processed_rows']}",
                f"- Exact duplicates removed: {record['exact_duplicates_removed']}",
                f"- Missing after normalization: {record['processed_missing']}",
                "",
            ]
        )
    report = generated / "DATA_QUALITY.md"
    report.write_text("\n".join(markdown))
    paths[report.name] = str(report)
    return paths


def prepare_dataset(archive_path: Path, project_root: Path) -> PreparationResult:
    """Validate, preserve, normalize, and document the authoritative dataset."""
    archive_path = archive_path.resolve(strict=True)
    root = project_root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    raw_root = root / "datasets" / "raw"
    processed_root = root / "datasets" / "processed"
    metadata_root = root / "datasets" / "metadata"
    archive_hash = sha256_file(archive_path)
    with zipfile.ZipFile(archive_path) as archive:
        validate_members(archive, set(TABLE_SPECS))

    with tempfile.TemporaryDirectory(prefix=".fireline-prepare-", dir=root) as temporary:
        stage = Path(temporary)
        staged_raw = stage / "raw"
        staged_processed = stage / "processed"
        staged_metadata = stage / "metadata"
        staged_processed.mkdir()
        extract_validated(archive_path, staged_raw, set(TABLE_SPECS))

        tables: dict[str, pd.DataFrame] = {}
        raw_tables: dict[str, pd.DataFrame] = {}
        evidence_by_table: dict[str, dict[str, Any]] = {}
        quality: list[dict[str, Any]] = []
        for name, spec in TABLE_SPECS.items():
            raw = pd.read_csv(staged_raw / name)
            _validate_schema(raw, name, spec)
            processed, evidence = _normalize(name, raw)
            _validate_processed(name, processed, spec)
            raw_tables[name] = raw
            evidence_by_table[name] = evidence
            tables[name] = processed
        _validate_relations(tables)

        staged_outputs: dict[str, Path] = {}
        for name in TABLE_SPECS:
            raw = raw_tables[name]
            processed = tables[name]
            destination = staged_processed / (
                f"{name.replace('/', '__').removesuffix('.csv')}.parquet"
            )
            processed.to_parquet(destination, index=False, compression="zstd")
            quality.append(
                _quality_record(
                    name,
                    raw,
                    processed,
                    evidence_by_table[name],
                    sha256_file(staged_raw / name),
                    sha256_file(destination),
                )
            )
            staged_outputs[name] = destination
        staged_reports = _write_reports(
            staged_metadata, archive_path, archive_hash, quality, tables
        )

        for directory in (raw_root, processed_root, metadata_root / "generated"):
            directory.mkdir(parents=True, exist_ok=True)
            if not directory.resolve().is_relative_to(root):
                raise ValueError(f"output directory escapes project root: {directory}")
        for name in TABLE_SPECS:
            target = raw_root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.parent.resolve().is_relative_to(root):
                raise ValueError(f"raw output path escapes project root: {target}")
        for name in TABLE_SPECS:
            source = staged_raw / name
            target = raw_root / name
            source.replace(target)

        output_paths: dict[str, str] = {}
        for name, source in staged_outputs.items():
            target = processed_root / source.name
            source.replace(target)
            output_paths[name] = str(target)
        reports: dict[str, str] = {}
        for filename, source_text in staged_reports.items():
            source = Path(source_text)
            target = metadata_root / "generated" / filename
            source.replace(target)
            reports[filename] = str(target)
        return PreparationResult(archive_hash, output_paths, reports)
