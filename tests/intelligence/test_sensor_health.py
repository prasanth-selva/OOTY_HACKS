from __future__ import annotations

from pathlib import Path

import pandas as pd

from fireline.intelligence.sensor_health import (
    STALE_AFTER_STEPS,
    load_sensor_health,
    sensor_health,
)


def _terrain(prepared_root: Path) -> pd.DataFrame:
    return pd.read_parquet(
        prepared_root / "datasets" / "processed" / "core_reference__terrain.parquet"
    )


def _packets() -> tuple[pd.DataFrame, pd.DataFrame]:
    thermal_rows = [
        # Delayed packet for cell C0000
        ("TEST", "T1", "DRONE_A", "C0000", 8, 9, 0.8, 0.9),
        # Agreeing observation for cell C0000
        ("TEST", "T2", "DRONE_B", "C0000", 8, 8, 0.8, 0.9),
        # Conflicting observations for cell C0001
        ("TEST", "T3", "DRONE_A", "C0001", 8, 8, 0.9, 0.9),
        ("TEST", "T4", "DRONE_B", "C0001", 8, 8, 0.1, 0.9),
        # Stale observation for cell C0002
        ("TEST", "T5", "SAT_A", "C0002", 5, 5, 0.2, 0.8),
        # Excluded: arrives after cutoff
        ("TEST", "T6", "GROUND_A", "C0003", 14, 16, 0.7, 0.9),
        # Excluded: impossible future event claiming availability
        ("TEST", "T7", "GROUND_A", "C0004", 16, 16, 0.7, 0.9),
        # Excluded: invalid quality hint
        ("TEST", "T8", "GROUND_A", "C0005", 10, 10, 0.7, 1.5),
        # Excluded: other scenario
        ("OTHER", "T9", "GROUND_A", "C0006", 10, 10, 0.7, 0.9),
    ]
    thermal = pd.DataFrame(
        thermal_rows,
        columns=[
            "scenario_id",
            "packet_id",
            "source_id",
            "cell_id",
            "event_step",
            "available_step",
            "thermal_value",
            "quality_hint",
        ],
    )
    weather = pd.DataFrame(
        [
            ("TEST", "W1", "STATION_A", 8, 10, 6.0, 120.0, 30.0, 35.0),
            ("TEST", "W2", "STATION_A", 12, 12, 7.0, 130.0, 31.0, float("nan")),
            ("TEST", "W3", "STATION_A", 20, 20, 9.0, 140.0, 33.0, 20.0),
        ],
        columns=[
            "scenario_id",
            "packet_id",
            "station_id",
            "event_step",
            "available_step",
            "wind_speed",
            "wind_from_deg",
            "temp_c",
            "humidity_pct",
        ],
    )
    return thermal, weather


def test_sensor_health_counts_delays_conflicts_and_blackout(prepared_root: Path) -> None:
    terrain = _terrain(prepared_root)
    thermal, weather = _packets()
    cutoff = 15
    result = sensor_health(terrain, thermal, weather, "TEST", cutoff)
    overall = result["overall"]
    valid_packets = 5  # T1-T5
    observed_cells = 3  # C0000, C0001, C0002
    assert overall["available_packets"] == valid_packets
    assert overall["delayed_packets"] == 1
    assert overall["observed_cells"] == observed_cells
    assert overall["blackout_cells"] == len(terrain) - observed_cells
    assert overall["conflict_cells"] == 1
    latest_ages = [cutoff - 8, cutoff - 8, cutoff - 5]
    expected_stale = sum(1 for age in latest_ages if age > STALE_AFTER_STEPS)
    assert overall["stale_cells"] == expected_stale
    assert overall["max_delay_steps"] == 1
    assert 0.0 < overall["mean_reliability"] <= 1.0
    assert overall["mean_quality_hint"] == round((0.9 + 0.9 + 0.9 + 0.9 + 0.8) / 5, 4)

    sources = {row["source_id"]: row for row in result["sources"]}
    assert set(sources) == {"DRONE_A", "DRONE_B", "SAT_A"}
    assert sources["DRONE_A"]["packets_available"] == 2
    assert sources["DRONE_B"]["packets_available"] == 2
    assert sources["SAT_A"]["packets_available"] == 1
    assert sources["DRONE_A"]["delayed_packets"] == 1
    assert sum(row["packets_available"] for row in result["sources"]) == valid_packets
    reliabilities = [row["mean_reliability"] for row in result["sources"]]
    assert reliabilities == sorted(reliabilities, reverse=True)

    weather_summary = result["weather"]
    assert weather_summary["available_packets"] == 2  # W1 and W2 at cutoff 15
    assert weather_summary["stations_reporting"] == 1
    assert weather_summary["delayed_packets"] == 1
    assert weather_summary["missing_components"]["humidity_pct"] == 1


def test_total_blackout_is_reported_without_fabricating_signals(prepared_root: Path) -> None:
    terrain = _terrain(prepared_root)
    thermal, weather = _packets()
    result = sensor_health(terrain, thermal.iloc[0:0], weather.iloc[0:0], "TEST", 15)
    overall = result["overall"]
    assert overall["available_packets"] == 0
    assert overall["observed_cells"] == 0
    assert overall["blackout_cells"] == len(terrain) == 4096
    assert overall["mean_reliability"] == 0.0
    assert result["sources"] == []
    assert result["weather"]["available_packets"] == 0


def test_sensor_health_matches_official_data_at_checkpoint(prepared_root: Path) -> None:
    processed = prepared_root / "datasets" / "processed"
    tables = (
        pd.read_parquet(processed / "core_reference__terrain.parquet"),
        pd.read_parquet(processed / "thermal_packets.parquet"),
        pd.read_parquet(processed / "weather_packets.parquet"),
    )
    direct = sensor_health(*tables, "CAL01", 18)
    loaded = load_sensor_health(prepared_root, "CAL01", 18)
    assert direct == loaded
    assert loaded["overall"]["observed_cells"] > 0
    assert {row["source_id"] for row in loaded["sources"]} <= {
        "DRONE_A",
        "DRONE_B",
        "SAT_A",
        "GROUND_A",
    }
