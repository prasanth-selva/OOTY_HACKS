from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from fireline.intelligence.prediction import (
    FEATURES,
    PROBABILITY_COLUMNS,
    PredictionError,
    build_feature_frame,
    export_blind_predictions,
    project_probabilities,
    train_models,
    validate_export,
)


def test_probability_projection_enforces_official_logic() -> None:
    raw = np.array([[1.2, 0.3, 0.9, 0.2], [-1.0, 0.8, 0.4, 2.0]])
    projected = project_probabilities(raw)
    assert ((projected >= 0) & (projected <= 1)).all()
    assert (projected[:, 0] <= projected[:, 1]).all()
    assert (projected[:, 2] <= projected[:, 3]).all()
    assert (projected[:, 3] <= 1.0 - projected[:, 1] + 1e-12).all()


def test_export_validator_rejects_duplicates_and_inconsistent_probabilities() -> None:
    frame = pd.DataFrame(
        {
            "scenario_id": ["BLIND01"],
            "cutoff_step": [18],
            "cell_id": ["C0000"],
            PROBABILITY_COLUMNS[0]: [0.8],
            PROBABILITY_COLUMNS[1]: [0.2],
            PROBABILITY_COLUMNS[2]: [0.1],
            PROBABILITY_COLUMNS[3]: [0.05],
        }
    )
    with pytest.raises(PredictionError):
        validate_export(frame)
    consistent = frame.copy()
    consistent[list(PROBABILITY_COLUMNS)] = [0.1, 0.2, 0.1, 0.2]
    with pytest.raises(PredictionError, match="duplicate"):
        validate_export(pd.concat([consistent, consistent], ignore_index=True))


def test_training_serialization_and_blind_export_are_reproducible(prepared_root: Path) -> None:
    result = train_models(prepared_root)
    metadata = json.loads(Path(result.metadata_path).read_text())
    bundle = joblib.load(result.model_path)
    assert metadata["authorized_training_scenarios"] == ["CAL01"]
    assert bundle["authorized_training_scenarios"] == ["CAL01"]
    assert bundle["features"] == list(FEATURES)
    assert set(bundle["selected_predictors"]) == {
        "burning_now",
        "affected_now",
        "new_affected_3",
        "new_affected_6",
    }
    assert all(
        predictor
        in {"logistic", "random_forest", "extra_trees", "hist_gradient_boosting", "xgboost"}
        for predictor in bundle["selected_predictors"].values()
    )
    assert set(bundle["calibrators"]) == set(bundle["selected_predictors"])
    assert set(bundle["thresholds"]) == set(bundle["selected_predictors"])
    assert metadata["validation"]["method"].startswith("rolling_origin")
    assert metadata["validation"]["development_cutoffs"] == [30, 42, 54]
    assert metadata["validation"]["inspected_evaluation_cutoff"] == 66
    for target, values in metadata["validation"]["targets"].items():
        assert values["selected_predictor"] == bundle["selected_predictors"][target]
        assert values["selected_threshold"] > 0
        for candidate in values["development"].values():
            assert {fold["validation_cutoff"] for fold in candidate["folds"]} == {30, 42, 54}
            assert all(fold["validation_cutoff"] != 66 for fold in candidate["folds"])
    for model in bundle["models"].values():
        assert model.named_steps["model"].classes_.tolist() == [0, 1]

    first_path = export_blind_predictions(prepared_root, prepared_root / "first.csv")
    second_path = export_blind_predictions(prepared_root, prepared_root / "second.csv")
    assert first_path.read_bytes() == second_path.read_bytes()
    frame = pd.read_csv(first_path)
    validate_export(frame, expected_rows=40960)
    assert set(frame["scenario_id"]) == {"BLIND01", "BLIND02"}
    assert frame.groupby(["scenario_id", "cutoff_step"]).size().eq(4096).all()


def test_spatial_features_encode_propagation_phase_without_truth(prepared_root: Path) -> None:
    features = build_feature_frame(prepared_root, "CAL01", [18, 54])
    assert not ({"burning_now", "new_affected_3"} & set(features.columns))
    ignition = features.loc[features["cell_id"].eq("C2015")]
    assert ignition["ignition_distance_cells"].eq(0.0).all()
    cell = features.loc[features["cell_id"].eq("C2016")].sort_values("cutoff_step")
    assert cell["ignition_distance_cells"].nunique() == 1
    assert cell["radial_speed_cells_per_step"].iloc[0] > cell["radial_speed_cells_per_step"].iloc[1]
