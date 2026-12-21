from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from fireline.data.pipeline import (
    SchemaError,
    _normalize,
    _validate_relations,
    available_at_checkpoint,
    prepare_dataset,
    sha256_file,
)
from fireline.data.specs import TABLE_SPECS


def table(root: Path, name: str) -> pd.DataFrame:
    return pd.read_parquet(root / "datasets" / "processed" / name)


def all_tables(root: Path) -> dict[str, pd.DataFrame]:
    return {
        name: table(root, f"{name.replace('/', '__').removesuffix('.csv')}.parquet")
        for name in TABLE_SPECS
    }


def test_prepare_is_reproducible_and_does_not_modify_archive(
    tmp_path: Path, official_archive: Path
) -> None:
    before = sha256_file(official_archive)
    first = prepare_dataset(official_archive, tmp_path)
    inventory = Path(first.report_paths["dataset_inventory.json"])
    first_inventory_hash = sha256_file(inventory)
    first_terrain_hash = sha256_file(Path(first.processed_tables["core_reference/terrain.csv"]))
    second = prepare_dataset(official_archive, tmp_path)
    assert first.archive_sha256 == second.archive_sha256 == before
    assert sha256_file(official_archive) == before
    assert sha256_file(inventory) == first_inventory_hash
    assert (
        sha256_file(Path(second.processed_tables["core_reference/terrain.csv"]))
        == first_terrain_hash
    )


def test_terrain_has_complete_normalized_grid(prepared_root: Path) -> None:
    terrain = table(prepared_root, "core_reference__terrain.parquet")
    assert len(terrain) == terrain["cell_id"].nunique() == 4096
    assert set(terrain["elevation_unit"]) == {"m"}
    assert terrain["fuel_density"].dropna().between(0, 1).all()
    numeric_id = terrain["cell_id"].str[1:].astype(int)
    assert numeric_id.eq((terrain["y_m"] // 100) * 64 + terrain["x_m"] // 100).all()


def test_packet_units_ranges_and_duplicates_are_normalized(prepared_root: Path) -> None:
    thermal = table(prepared_root, "thermal_packets.parquet")
    weather = table(prepared_root, "weather_packets.parquet")
    assert set(thermal["thermal_unit"]) == {"fraction"}
    assert thermal["thermal_value"].dropna().between(0, 1).all()
    assert not thermal["packet_id"].duplicated().any()
    assert set(weather["speed_unit"]) == {"m/s"}
    assert weather["wind_from_deg"].dropna().between(0, 360, inclusive="left").all()
    assert weather["humidity_pct"].dropna().between(0, 100).all()
    assert not weather["packet_id"].duplicated().any()


def test_availability_filter_blocks_future_arrivals() -> None:
    packets = pd.DataFrame(
        {
            "scenario_id": ["CAL01", "CAL01", "CAL01", "BLIND01"],
            "event_step": [1, 1, 20, 1],
            "available_step": [4, 6, 5, 4],
            "value": [10, 999, 20, 30],
        }
    )
    result = available_at_checkpoint(packets, "CAL01", 5)
    assert result["value"].tolist() == [10, 20]
    assert result["available_step"].le(5).all()
    assert 999 not in result["value"].tolist()


def test_unknown_measurement_unit_is_rejected() -> None:
    frame = pd.DataFrame(
        {
            "station_id": ["S1"],
            "hour": [0],
            "x_m": [350],
            "y_m": [350],
            "wind_speed": [5.0],
            "speed_unit": ["knots"],
            "wind_from_deg": [45.0],
            "temp_c": [20.0],
            "humidity_pct": [50.0],
        }
    )
    with pytest.raises(SchemaError, match="unsupported values"):
        _normalize("core_reference/weather.csv", frame)


def test_cross_table_validation_rejects_blind_truth(prepared_root: Path) -> None:
    tables = all_tables(prepared_root)
    injected = tables["calibration_truth.csv"].iloc[[0]].copy()
    injected["scenario_id"] = "BLIND01"
    tables["calibration_truth.csv"] = pd.concat(
        [tables["calibration_truth.csv"], injected], ignore_index=True
    )
    with pytest.raises(SchemaError, match="truth must exist only"):
        _validate_relations(tables)


def test_cross_table_validation_rejects_invalid_truth_domain(prepared_root: Path) -> None:
    tables = all_tables(prepared_root)
    tables["calibration_truth.csv"].loc[0, "burning_now"] = 2
    with pytest.raises(SchemaError, match="targets must be binary"):
        _validate_relations(tables)


def test_cross_table_validation_rejects_invalid_transition_target(
    prepared_root: Path,
) -> None:
    tables = all_tables(prepared_root)
    tables["core_reference/historical_transitions.csv"].loc[0, "ignited_next_step"] = 2
    with pytest.raises(SchemaError, match="transition targets must be binary"):
        _validate_relations(tables)


def test_cross_table_validation_rejects_out_of_bounds_weather_coordinate(
    prepared_root: Path,
) -> None:
    tables = all_tables(prepared_root)
    tables["weather_packets.csv"].loc[0, "x_m"] = 6450
    with pytest.raises(SchemaError, match="outside the official grid"):
        _validate_relations(tables)


def test_failed_validation_does_not_replace_published_outputs(
    tmp_path: Path, official_archive: Path
) -> None:
    project = tmp_path / "project"
    prepare_dataset(official_archive, project)
    canonical = project / "datasets" / "processed" / "core_reference__weather.parquet"
    before = sha256_file(canonical)
    raw_before = sha256_file(project / "datasets" / "raw" / "core_reference" / "weather.csv")

    bad_archive = tmp_path / "bad-unit.zip"
    with zipfile.ZipFile(official_archive) as source, zipfile.ZipFile(bad_archive, "w") as sink:
        for item in source.infolist():
            data = source.read(item)
            if item.filename == "core_reference/weather.csv":
                data = data.replace(b",m/s,", b",knots,", 1)
            sink.writestr(item, data)

    with pytest.raises(SchemaError, match="unsupported values"):
        prepare_dataset(bad_archive, project)
    assert sha256_file(canonical) == before
    assert (
        sha256_file(project / "datasets" / "raw" / "core_reference" / "weather.csv") == raw_before
    )


def test_reports_are_evidence_backed(prepared_root: Path) -> None:
    report_dir = prepared_root / "datasets" / "metadata" / "generated"
    quality = json.loads((report_dir / "data_quality.json").read_text())
    by_name = {item["table"]: item for item in quality["tables"]}
    assert by_name["core_reference/terrain.csv"]["exact_duplicates_removed"] == 90
    assert by_name["thermal_packets.csv"]["exact_duplicates_removed"] == 1354
    assert by_name["weather_packets.csv"]["exact_duplicates_removed"] == 171
    assert len(by_name["thermal_packets.csv"]["source_sha256"]) == 64
    assert len(by_name["thermal_packets.csv"]["processed_sha256"]) == 64
    assert (report_dir / "DATA_QUALITY.md").is_file()
