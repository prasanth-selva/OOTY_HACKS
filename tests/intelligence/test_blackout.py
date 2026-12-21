from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from fireline.intelligence.blackout import reconstruct_checkpoint


def prepared_tables(root: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    processed = root / "datasets" / "processed"
    return (
        pd.read_parquet(processed / "core_reference__terrain.parquet"),
        pd.read_parquet(processed / "thermal_packets.parquet"),
        pd.read_parquet(processed / "weather_packets.parquet"),
    )


def test_reconstructs_complete_grid_with_consistent_probabilities(prepared_root: Path) -> None:
    terrain, thermal, weather = prepared_tables(prepared_root)
    result = reconstruct_checkpoint(terrain, thermal, weather, "CAL01", 18)
    assert len(result) == result["cell_id"].nunique() == 4096
    assert result["cell_id"].iloc[0] == "C0000"
    assert result["cell_id"].iloc[-1] == "C4095"
    for column in (
        "active_probability",
        "affected_probability",
        "observation_confidence",
        "state_confidence",
        "uncertainty",
        "sensor_reliability",
    ):
        assert result[column].between(0, 1).all()
    assert result["active_probability"].le(result["affected_probability"]).all()
    assert result.loc[result["land_cover"].eq("rock"), "affected_probability"].eq(0).all()
    assert result["sensor_coverage"].sum() > 0


def test_future_packets_cannot_change_checkpoint_reconstruction(prepared_root: Path) -> None:
    terrain, thermal, weather = prepared_tables(prepared_root)
    baseline = reconstruct_checkpoint(terrain, thermal, weather, "CAL01", 18)

    future_thermal = thermal.iloc[[0]].copy()
    future_thermal["scenario_id"] = "CAL01"
    future_thermal["packet_id"] = "FUTURE-THERMAL"
    future_thermal["cell_id"] = "C0000"
    future_thermal["event_step"] = 18
    future_thermal["available_step"] = 19
    future_thermal["thermal_value"] = 1.0
    future_thermal["quality_hint"] = 1.0
    thermal_with_future = pd.concat([thermal, future_thermal], ignore_index=True)

    future_weather = weather.iloc[[0]].copy()
    future_weather["scenario_id"] = "CAL01"
    future_weather["packet_id"] = "FUTURE-WEATHER"
    future_weather["event_step"] = 18
    future_weather["available_step"] = 19
    future_weather["wind_speed"] = 99.0
    weather_with_future = pd.concat([weather, future_weather], ignore_index=True)

    reconstructed = reconstruct_checkpoint(
        terrain, thermal_with_future, weather_with_future, "CAL01", 18
    )
    pd.testing.assert_frame_equal(baseline, reconstructed)


def test_future_event_is_ignored_even_if_arrival_claims_it_is_available(
    prepared_root: Path,
) -> None:
    terrain, thermal, weather = prepared_tables(prepared_root)
    empty_thermal = thermal.iloc[:0].copy()
    empty_weather = weather.iloc[:0].copy()
    baseline = reconstruct_checkpoint(terrain, empty_thermal, empty_weather, "TEST", 10)

    impossible_thermal = thermal.iloc[[0]].copy()
    impossible_thermal["scenario_id"] = "TEST"
    impossible_thermal["packet_id"] = "FUTURE-EVENT-THERMAL"
    impossible_thermal["cell_id"] = "C0000"
    impossible_thermal["event_step"] = 11
    impossible_thermal["available_step"] = 10
    impossible_thermal["thermal_value"] = 1.0
    impossible_thermal["quality_hint"] = 1.0

    impossible_weather = weather.iloc[[0]].copy()
    impossible_weather["scenario_id"] = "TEST"
    impossible_weather["packet_id"] = "FUTURE-EVENT-WEATHER"
    impossible_weather["event_step"] = 11
    impossible_weather["available_step"] = 10
    impossible_weather["wind_speed"] = 99.0

    reconstructed = reconstruct_checkpoint(
        terrain, impossible_thermal, impossible_weather, "TEST", 10
    )
    pd.testing.assert_frame_equal(baseline, reconstructed)


def test_lone_source_is_capped_and_quality_changes_state_estimate(prepared_root: Path) -> None:
    terrain, thermal, weather = prepared_tables(prepared_root)
    packets = thermal.iloc[:0].copy()
    packet = {
        "scenario_id": "TEST",
        "packet_id": "LONE",
        "source_id": "DRONE_A",
        "cell_id": "C0000",
        "event_step": 10,
        "available_step": 10,
        "thermal_value": 1.0,
        "thermal_unit": "fraction",
        "quality_hint": 1.0,
    }
    high_quality = pd.concat([packets, pd.DataFrame([packet])], ignore_index=True)
    low_quality = high_quality.copy()
    low_quality["quality_hint"] = 0.0

    high = reconstruct_checkpoint(terrain, high_quality, weather, "TEST", 10)
    low = reconstruct_checkpoint(terrain, low_quality, weather, "TEST", 10)
    high_cell = high.loc[high["cell_id"].eq("C0000")].iloc[0]
    low_cell = low.loc[low["cell_id"].eq("C0000")].iloc[0]

    assert 0.0 < high_cell["thermal_current"] < 1.0
    assert high_cell["sensor_reliability"] <= 0.60
    assert high_cell["thermal_current"] > low_cell["thermal_current"]
    assert high_cell["observation_confidence"] > low_cell["observation_confidence"]
    assert low_cell["thermal_current"] == 0.0


def test_conflicting_sources_reduce_reliability_and_raise_uncertainty(
    prepared_root: Path,
) -> None:
    terrain, thermal, weather = prepared_tables(prepared_root)
    packets = thermal.iloc[:0].copy()
    packets = pd.concat(
        [
            packets,
            pd.DataFrame(
                [
                    {
                        "scenario_id": "TEST",
                        "packet_id": "A",
                        "source_id": "DRONE_A",
                        "cell_id": "C0000",
                        "event_step": 10,
                        "available_step": 10,
                        "thermal_value": 0.0,
                        "thermal_unit": "fraction",
                        "quality_hint": 1.0,
                    },
                    {
                        "scenario_id": "TEST",
                        "packet_id": "B",
                        "source_id": "DRONE_B",
                        "cell_id": "C0000",
                        "event_step": 10,
                        "available_step": 10,
                        "thermal_value": 1.0,
                        "thermal_unit": "fraction",
                        "quality_hint": 1.0,
                    },
                ]
            ),
        ],
        ignore_index=True,
    )
    result = reconstruct_checkpoint(terrain, packets, weather, "TEST", 10)
    cell = result.loc[result["cell_id"].eq("C0000")].iloc[0]
    assert cell["source_count"] == 2
    assert cell["sensor_conflict"] == 1.0
    assert cell["mean_quality_hint"] == 1.0
    assert cell["mean_agreement"] < 0.2
    assert cell["sensor_reliability"] < 0.2
    assert cell["uncertainty"] > 0.7


def test_conflicting_history_cannot_make_cumulative_probability_certain(
    prepared_root: Path,
) -> None:
    terrain, thermal, weather = prepared_tables(prepared_root)
    packets = thermal.iloc[:0].copy()
    packets = pd.concat(
        [
            packets,
            pd.DataFrame(
                [
                    {
                        "scenario_id": "TEST",
                        "packet_id": "HISTORY-LOW",
                        "source_id": "DRONE_A",
                        "cell_id": "C0000",
                        "event_step": 5,
                        "available_step": 5,
                        "thermal_value": 0.0,
                        "thermal_unit": "fraction",
                        "quality_hint": 1.0,
                    },
                    {
                        "scenario_id": "TEST",
                        "packet_id": "HISTORY-HIGH",
                        "source_id": "DRONE_B",
                        "cell_id": "C0000",
                        "event_step": 5,
                        "available_step": 5,
                        "thermal_value": 1.0,
                        "thermal_unit": "fraction",
                        "quality_hint": 1.0,
                    },
                ]
            ),
        ],
        ignore_index=True,
    )
    result = reconstruct_checkpoint(terrain, packets, weather, "TEST", 10)
    cell = result.loc[result["cell_id"].eq("C0000")].iloc[0]
    assert 0.0 < cell["affected_probability"] < 0.5


def test_rock_observation_does_not_spread_into_neighbor_features(prepared_root: Path) -> None:
    terrain, thermal, weather = prepared_tables(prepared_root)
    indexed = terrain.assign(cell_index=terrain["cell_id"].str[1:].astype(int)).set_index(
        "cell_index"
    )
    rock_index = next(
        index
        for index in indexed.index[indexed["land_cover"].eq("rock")]
        if any(
            neighbor in indexed.index and indexed.loc[neighbor, "land_cover"] != "rock"
            for neighbor in (
                index - 65,
                index - 64,
                index - 63,
                index - 1,
                index + 1,
                index + 63,
                index + 64,
                index + 65,
            )
            if abs(neighbor // 64 - index // 64) <= 1
        )
    )
    neighbor_index = next(
        neighbor
        for neighbor in (
            rock_index - 65,
            rock_index - 64,
            rock_index - 63,
            rock_index - 1,
            rock_index + 1,
            rock_index + 63,
            rock_index + 64,
            rock_index + 65,
        )
        if neighbor in indexed.index
        and abs(neighbor // 64 - rock_index // 64) <= 1
        and indexed.loc[neighbor, "land_cover"] != "rock"
    )
    packets = thermal.iloc[:0].copy()
    packets = pd.concat(
        [
            packets,
            pd.DataFrame(
                [
                    {
                        "scenario_id": "TEST",
                        "packet_id": "ROCK-HOT",
                        "source_id": "DRONE_A",
                        "cell_id": f"C{rock_index:04d}",
                        "event_step": 10,
                        "available_step": 10,
                        "thermal_value": 1.0,
                        "thermal_unit": "fraction",
                        "quality_hint": 1.0,
                    }
                ]
            ),
        ],
        ignore_index=True,
    )
    result = reconstruct_checkpoint(terrain, packets, weather, "TEST", 10).set_index("cell_id")
    rock = result.loc[f"C{rock_index:04d}"]
    neighbor = result.loc[f"C{neighbor_index:04d}"]
    assert rock["thermal_current"] == 0.0
    assert rock["affected_probability"] == 0.0
    assert neighbor["neighbor_observation_count"] == 0.0
    assert neighbor["active_probability"] == 0.0
    assert neighbor["affected_probability"] == 0.0


def test_invalid_weather_components_are_masked_independently(prepared_root: Path) -> None:
    terrain, thermal, weather = prepared_tables(prepared_root)
    packets = weather.iloc[:0].copy()
    packets = pd.concat(
        [
            packets,
            pd.DataFrame(
                [
                    {
                        "scenario_id": "TEST",
                        "packet_id": "WEATHER-A",
                        "station_id": "S00",
                        "event_step": 10,
                        "available_step": 10,
                        "x_m": 350,
                        "y_m": 350,
                        "wind_speed": 999.0,
                        "speed_unit": "m/s",
                        "wind_from_deg": 90.0,
                        "temp_c": 20.0,
                        "humidity_pct": 50.0,
                    },
                    {
                        "scenario_id": "TEST",
                        "packet_id": "WEATHER-B",
                        "station_id": "S01",
                        "event_step": 10,
                        "available_step": 10,
                        "x_m": 1150,
                        "y_m": 350,
                        "wind_speed": 10.0,
                        "speed_unit": "m/s",
                        "wind_from_deg": 720.0,
                        "temp_c": 999.0,
                        "humidity_pct": 150.0,
                    },
                ]
            ),
        ],
        ignore_index=True,
    )
    result = reconstruct_checkpoint(terrain, thermal.iloc[:0], packets, "TEST", 10)
    weather_state = result.iloc[0]
    assert weather_state["wind_speed_ms"] == 10.0
    assert np.isclose(weather_state["wind_from_sin"], 1.0)
    assert np.isclose(weather_state["wind_from_cos"], 0.0, atol=1e-12)
    assert weather_state["temperature_c"] == 20.0
    assert weather_state["humidity_fraction"] == 0.5


def test_missing_scenario_returns_explicit_unknown_state(prepared_root: Path) -> None:
    terrain, thermal, weather = prepared_tables(prepared_root)
    result = reconstruct_checkpoint(terrain, thermal, weather, "MISSING", 18)
    assert result["sensor_coverage"].eq(0).all()
    assert result["active_probability"].eq(0).all()
    assert result["affected_probability"].eq(0).all()
    assert result["observation_confidence"].eq(0).all()
    assert result["uncertainty"].eq(1).all()
    assert result["weather_observation_count"].eq(0).all()
    assert result["weather_confidence"].eq(0).all()
