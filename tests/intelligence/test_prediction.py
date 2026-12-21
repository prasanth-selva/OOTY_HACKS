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
    assert bundle["selected_predictors"] == {
        "burning_now": "logistic",
        "affected_now": "logistic",
        "new_affected_3": "reconstruction_baseline",
        "new_affected_6": "reconstruction_baseline",
    }
    assert metadata["validation"]["split"]["method"] == "forward_checkpoint_holdout"
    assert metadata["validation"]["split"]["validation_cutoff"] == 66

    first_path = export_blind_predictions(prepared_root, prepared_root / "first.csv")
    second_path = export_blind_predictions(prepared_root, prepared_root / "second.csv")
    assert first_path.read_bytes() == second_path.read_bytes()
    frame = pd.read_csv(first_path)
    validate_export(frame, expected_rows=40960)
    assert set(frame["scenario_id"]) == {"BLIND01", "BLIND02"}
    assert frame.groupby(["scenario_id", "cutoff_step"]).size().eq(4096).all()
