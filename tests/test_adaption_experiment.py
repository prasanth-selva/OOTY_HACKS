from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import pandas as pd


def _module():
    path = Path(__file__).parents[1] / "scripts" / "evaluate_adaption_experiment.py"
    spec = importlib.util.spec_from_file_location("evaluate_adaption_experiment", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _case() -> dict[str, object]:
    return {
        "case_id": "synthetic-001",
        "thermal_current": 0.2,
        "thermal_peak": 0.4,
        "observation_age_steps": 3,
        "source_count": 2,
        "sensor_reliability": 0.7,
        "sensor_conflict": 0.2,
        "observation_confidence": 0.6,
        "sensor_coverage": 0.5,
        "state_confidence": 0.6,
        "uncertainty": 0.4,
        "wind_speed_ms": 8.0,
        "wind_from_sin": 0.0,
        "wind_from_cos": 1.0,
        "radial_speed_cells_per_step": 0.4,
        "active_density_r2": 0.1,
        "affected_density_r2": 0.2,
        "coverage_density_r2": 0.5,
        "distance_to_active_evidence": 2.0,
        "wind_aligned_active": 0.1,
        "wind_cross_active": 0.05,
        "outward_slope": 0.01,
        "fuel_continuity_r2": 0.8,
        "moisture_mean_r2": 0.3,
        "outward_moisture_gradient": -0.01,
        "land_cover": "forest",
        "burning_now": 0,
        "affected_now": 0,
        "new_affected_3": 0,
        "new_affected_6": 1,
        "rationale": "Synthetic stress case.",
    }


def test_adaption_case_validator_accepts_logically_consistent_case() -> None:
    module = _module()
    result = module._validate_case(_case())
    assert result["case_id"] == "synthetic-001"
    assert result["new_affected_6"] == 1


def test_adaption_case_validator_rejects_target_inconsistency() -> None:
    module = _module()
    case = _case()
    case["affected_now"] = 1
    with pytest.raises(ValueError, match="already affected"):
        module._validate_case(case)


def test_adaption_parser_rejects_competition_identifiers() -> None:
    module = _module()
    with pytest.raises(ValueError, match="prohibited"):
        module._parse_json_object('{"case_id":"BLIND01"}')


def test_synthetic_alignment_preserves_model_values_and_adds_missing_metadata() -> None:
    module = _module()
    synthetic = module._synthetic_frame([module._validate_case(_case())])
    columns = pd.Index(["case_id", "thermal_current", "elevation_unit", "cell_index"])
    aligned = module._align_synthetic_frame(synthetic, columns)
    assert list(aligned.columns) == list(columns)
    assert aligned.loc[0, "thermal_current"] == pytest.approx(0.2)
    assert pd.isna(aligned.loc[0, "elevation_unit"])
    assert pd.isna(aligned.loc[0, "cell_index"])
