from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fireline.intelligence.forecast import (
    ForecastError,
    load_physics_fusion,
    validate_fusion_artifact,
)
from fireline.intelligence.prediction import PROBABILITY_COLUMNS, predict_checkpoint


def test_fusion_artifact_is_valid_and_preserves_development_discrimination(
    trained_root: Path,
) -> None:
    artifact = load_physics_fusion(trained_root)
    assert artifact is not None
    validate_fusion_artifact(artifact)
    assert artifact["authorized_scenarios"] == ["CAL01"]
    assert artifact["training_cutoffs"] == [18, 30, 42, 54]
    assert artifact["validation_cutoff"] == 54
    assert artifact["holdout_cutoff"] == 66
    assert artifact["physics_config"]["members"] == 24
    weights = artifact["fusion_weights"]
    assert set(weights) == {"new_30m", "new_60m"}
    for target in ("new_affected_3", "new_affected_6"):
        holdout = artifact["holdout"][target]
        assert holdout["status"] == "previously_inspected_evaluation_not_pristine"
        assert holdout["fused_selected"]["row_count"] == 4096
        assert 0.0 <= holdout["fused_selected"]["brier_score"] <= 1.0
    for values in artifact["weight_selection"].values():
        rows = values["brier_by_weight"]
        baseline = next(row for row in rows if row["weight_on_physics"] == 0.0)
        selected = next(
            row for row in rows if row["weight_on_physics"] == values["selected_weight_on_physics"]
        )
        assert selected["pr_auc"] >= 0.98 * baseline["pr_auc"]
        assert selected["roc_auc"] >= 0.98 * baseline["roc_auc"]

    metadata = json.loads((trained_root / "models" / "blackout_logistic.metadata.json").read_text())
    assert metadata["authorized_training_scenarios"] == ["CAL01"]
    assert metadata["physics_fusion"]["fusion_weights"] == weights
    assert metadata["physics_fusion"]["holdout_cutoff"] == 66


def test_invalid_fusion_artifact_is_rejected(trained_root: Path) -> None:
    artifact = load_physics_fusion(trained_root)
    assert artifact is not None
    with pytest.raises(ForecastError):
        validate_fusion_artifact({**artifact, "authorized_scenarios": ["CAL01", "BLIND01"]})
    with pytest.raises(ForecastError):
        validate_fusion_artifact(
            {**artifact, "fusion_weights": {**artifact["fusion_weights"], "new_30m": 1.5}}
        )
    with pytest.raises(ForecastError):
        validate_fusion_artifact(
            {
                **artifact,
                "calibrators": {**artifact["calibrators"], "new_60m": {"slope": 1.0}},
            }
        )


def test_blind_predictions_obey_contract_and_are_deterministic(trained_root: Path) -> None:
    first = predict_checkpoint(trained_root, "BLIND01", 18)
    second = predict_checkpoint(trained_root, "BLIND01", 18)
    assert len(first) == 4096
    assert first["cell_id"].nunique() == 4096
    pd.testing.assert_frame_equal(first, second)
    assert {"scenario_id", "cutoff_step", "cell_id", *PROBABILITY_COLUMNS} <= set(first.columns)
    assert set(first["scenario_id"]) == {"BLIND01"}
    assert set(first["cutoff_step"]) == {18}
    for column in PROBABILITY_COLUMNS:
        values = first[column].to_numpy(dtype=float)
        assert np.isfinite(values).all()
        assert ((values >= 0.0) & (values <= 1.0)).all()
    burning, affected, new_30m, new_60m = PROBABILITY_COLUMNS
    assert (first[burning] <= first[affected] + 1e-12).all()
    assert (first[new_30m] <= first[new_60m] + 1e-12).all()
    assert (first[new_60m] <= 1.0 - first[affected] + 1e-12).all()
    artifact = load_physics_fusion(trained_root)
    assert artifact is not None
    for weight_key, name in (
        ("new_30m", "physics_calibrated_new_30m"),
        ("new_60m", "physics_calibrated_new_60m"),
    ):
        if artifact["fusion_weights"][weight_key] > 0:
            assert name in first.columns
            assert first[name].between(0.0, 1.0).all()
        else:
            assert name not in first.columns


@pytest.mark.parametrize(("scenario", "cutoff"), [("BLIND01", 66), ("BLIND02", 42)])
def test_predictions_work_for_other_blind_checkpoints(
    trained_root: Path, scenario: str, cutoff: int
) -> None:
    prediction = predict_checkpoint(trained_root, scenario, cutoff)
    assert len(prediction) == 4096
    assert set(prediction["scenario_id"]) == {scenario}
    assert set(prediction["cutoff_step"]) == {cutoff}
    burning, affected, new_30m, new_60m = PROBABILITY_COLUMNS
    assert (prediction[burning] <= prediction[affected] + 1e-12).all()
    assert (prediction[new_30m] <= prediction[new_60m] + 1e-12).all()
    assert prediction[new_60m].le(1.0 - prediction[affected] + 1e-12).all()


def test_future_packets_do_not_change_checkpoint_forecast(
    trained_root: Path, tmp_path: Path
) -> None:
    root = tmp_path / "project"
    shutil.copytree(trained_root / "datasets", root / "datasets")
    shutil.copytree(trained_root / "models", root / "models")
    archive = trained_root / "PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip"
    if archive.is_file():
        shutil.copy2(archive, root / archive.name)

    baseline = predict_checkpoint(root, "BLIND01", 18)

    processed = root / "datasets" / "processed"
    thermal_path = processed / "thermal_packets.parquet"
    weather_path = processed / "weather_packets.parquet"
    thermal = pd.read_parquet(thermal_path)
    weather = pd.read_parquet(weather_path)

    future_thermal = thermal.iloc[[0]].copy()
    future_thermal["scenario_id"] = "BLIND01"
    future_thermal["packet_id"] = "FUTURE-THERMAL"
    future_thermal["cell_id"] = "C0000"
    future_thermal["source_id"] = "GROUND_A"
    future_thermal["event_step"] = 18
    future_thermal["available_step"] = 19
    future_thermal["thermal_value"] = 1.0
    future_thermal["quality_hint"] = 1.0
    pd.concat([thermal, future_thermal], ignore_index=True).to_parquet(thermal_path, index=False)

    future_weather = weather.iloc[[0]].copy()
    future_weather["scenario_id"] = "BLIND01"
    future_weather["packet_id"] = "FUTURE-WEATHER"
    future_weather["event_step"] = 18
    future_weather["available_step"] = 19
    future_weather["wind_speed"] = 39.0
    future_weather["wind_from_deg"] = 10.0
    future_weather["temp_c"] = 48.0
    future_weather["humidity_pct"] = 5.0
    pd.concat([weather, future_weather], ignore_index=True).to_parquet(weather_path, index=False)

    modified = predict_checkpoint(root, "BLIND01", 18)
    pd.testing.assert_frame_equal(baseline, modified)
