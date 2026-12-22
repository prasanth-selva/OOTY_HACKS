"""API contract and integration tests against the repository's generated artifacts."""

from __future__ import annotations

import time
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def api(repo_root: Path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import backend.api.routes as routes
    from backend.core.jobs import JobManager
    from backend.main import app
    from backend.services.repository import Repository

    required = [
        repo_root / "models" / "blackout_logistic.joblib",
        repo_root / "models" / "blackout_logistic.metadata.json",
        repo_root / "models" / "physics_fusion.json",
        repo_root / "outputs" / "blind_predictions_provisional.csv",
        repo_root / "evaluation" / "strategy_benchmark_nominal.json",
        repo_root / "evaluation" / "strategy_benchmark_wind_shift.json",
    ]
    if not all(path.is_file() for path in required):
        pytest.skip("runtime artifacts are missing; run scripts/train_all.sh first")

    routes._repository = Repository(repo_root, cache_size=32)
    routes._jobs = JobManager(repo_root, max_workers=2, max_jobs=16)
    with TestClient(app) as client:
        yield client
    routes.shutdown_services()
    routes._repository = None


def _wait_for_job(api, job_id: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    payload: dict = {}
    while time.time() < deadline:
        response = api.get(f"/api/simulations/{job_id}")
        assert response.status_code == 200
        payload = response.json()
        if payload["status"] in {"completed", "failed", "cancelled"}:
            return payload
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not finish: {payload}")


def test_health_scenarios_and_metadata(api) -> None:
    response = api.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload.get("version")

    scenarios = api.get("/api/scenarios").json()
    ids = {item["scenario_id"] for item in scenarios["scenarios"]}
    assert ids == {"CAL01", "BLIND01", "BLIND02"}
    for item in scenarios["scenarios"]:
        assert item["checkpoints"] == [18, 30, 42, 54, 66]

    checkpoints = api.get("/api/scenarios/CAL01/checkpoints").json()
    assert len(checkpoints["checkpoints"]) == 5


def test_terrain_contract(api) -> None:
    response = api.get("/api/terrain")
    assert response.status_code == 200
    terrain = response.json()
    assert terrain["grid_size"] == 64
    assert terrain["cell_count"] == 4096
    assert terrain["cell_size_m"] == 100
    for field in (
        "elevation_m",
        "slope_deg",
        "fuel_density",
        "fuel_moisture",
        "land_cover",
        "burnable",
    ):
        assert len(terrain[field]) == 4096, field
    assert set(terrain["land_cover_codes"]) == {"forest", "shrub", "grass", "rock"}


def test_not_found_and_validation_errors(api) -> None:
    assert api.get("/api/blackout/UNKNOWN/18").status_code == 404
    assert api.get("/api/blackout/CAL01/19").status_code == 404
    assert api.get("/api/blackout/CAL01/abc").status_code == 422
    missing = api.get("/api/reports/DOES_NOT_EXIST.md")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert api.get("/api/strategies/comparison?tag=bad%20tag").status_code == 422


def test_blackout_forecast_and_overview_invariants(api) -> None:
    blackout = api.get("/api/blackout/BLIND01/18")
    assert blackout.status_code == 200
    payload = blackout.json()
    cells = payload["cells"]
    assert len(cells["active_probability"]) == 4096
    active = cells["active_probability"]
    affected = cells["affected_probability"]
    assert all(a <= b + 1e-12 for a, b in zip(active, affected, strict=True))
    summary = payload["summary"]
    assert summary["observed_cells"] + summary["blackout_cells"] == 4096
    assert payload["sensor_health"]["overall"]["blackout_cells"] == summary["blackout_cells"]

    forecast = api.get("/api/forecast/BLIND01/18")
    assert forecast.status_code == 200
    prediction = forecast.json()
    cells = prediction["cells"]
    burning = cells["probability_active_burning"]
    affected = cells["probability_cumulative_affected"]
    new_30m = cells["probability_new_affected_30m"]
    new_60m = cells["probability_new_affected_60m"]
    assert len(burning) == len(affected) == len(new_30m) == len(new_60m) == 4096
    for index in range(4096):
        assert burning[index] <= affected[index] + 1e-9
        assert new_30m[index] <= new_60m[index] + 1e-9
        assert new_60m[index] <= 1.0 - affected[index] + 1e-9
    model = prediction["model"]
    assert model["selected_predictors"]["burning_now"] in {
        "logistic",
        "random_forest",
        "extra_trees",
        "hist_gradient_boosting",
        "xgboost",
    }
    assert 0.0 <= model["fusion_weights"]["new_30m"] <= 1.0
    assert model["fusion_holdout"]["new_affected_3"]["pr_auc_fused"] > 0
    if model["fusion_weights"]["new_60m"] > 0:
        assert len(cells["physics_calibrated_new_60m"]) == 4096
    else:
        assert "physics_calibrated_new_60m" not in cells

    overview = api.get("/api/overview/BLIND01/18")
    assert overview.status_code == 200
    body = overview.json()
    assert isinstance(body["alerts"], list)
    assert body["forecast"]["cells_new_60m_above_20pct"] >= 0
    assert body["weather"] is not None

    health = api.get("/api/scenarios/BLIND01/sensor-health/18")
    assert health.status_code == 200
    assert health.json()["overall"]["observed_cells"] >= 0


def test_simulation_job_lifecycle_cache_trace_and_events(api) -> None:
    body = {
        "scenario_id": "CAL01",
        "cutoff_step": 42,
        "strategy": "optimized",
        "seed": 2026,
        "horizon_steps": 4,
        "initial_mode": "truth",
        "weather_source": "reference",
        "record_trace": True,
    }
    created = api.post("/api/simulations", json=body)
    assert created.status_code == 202
    job = _wait_for_job(api, created.json()["job_id"])
    assert job["status"] == "completed"
    assert job["from_cache"] is False
    result = job["result"]
    assert result["final_affected"] >= result["initial_affected"]
    assert result["constraint_violations"] == 0
    assert len(result["units"]) == 6
    job_id = job["job_id"]

    trace = api.get(f"/api/simulations/{job_id}/trace")
    assert trace.status_code == 200
    trace_payload = trace.json()
    assert trace_payload["steps"]
    assert trace_payload["steps"][0]["step"] == 0
    assert trace_payload["steps"][0]["metrics"]["affected_cells"] == result["initial_affected"]
    assert len(trace_payload["steps"][0]["active"]) == 4096

    cached = api.post("/api/simulations", json=body)
    assert cached.status_code == 202
    cached_job = _wait_for_job(api, cached.json()["job_id"])
    assert cached_job["status"] == "completed"
    assert cached_job["from_cache"] is True

    events = api.get(f"/api/simulations/{job_id}/events")
    assert events.status_code == 200
    assert "event:" in events.text
    assert "completed" in events.text

    listing = api.get("/api/simulations").json()
    assert any(item["job_id"] == job_id for item in listing["jobs"])


def test_simulation_request_validation(api) -> None:
    invalid_bodies = [
        # truth unavailable for blind scenarios
        {"scenario_id": "BLIND01", "cutoff_step": 18, "initial_mode": "truth", "horizon_steps": 3},
        # wind shift offset beyond horizon
        {
            "scenario_id": "CAL01",
            "cutoff_step": 42,
            "horizon_steps": 3,
            "wind_shift": {"at_offset": 5, "wind_from_deg": 270, "wind_speed_ms": 10},
        },
        {"scenario_id": "CAL01", "cutoff_step": 42, "horizon_steps": 100},
        {"scenario_id": "CAL01", "cutoff_step": 42, "strategy": "oracle"},
        {"scenario_id": "CAL01", "cutoff_step": 42, "blackout_sources": ["FAKE"]},
        {"scenario_id": "CAL01", "cutoff_step": 42, "unexpected": True},
    ]
    for body in invalid_bodies:
        response = api.post("/api/simulations", json=body)
        assert response.status_code == 422, body
    missing = api.post(
        "/api/simulations",
        json={"scenario_id": "CAL01", "cutoff_step": 19, "horizon_steps": 2},
    )
    assert missing.status_code == 404
    assert api.get("/api/simulations/does-not-exist").status_code == 404


def test_strategy_comparison_and_replay(api) -> None:
    nominal = api.get("/api/strategies/comparison?tag=nominal")
    assert nominal.status_code == 200
    report = nominal.json()
    assert set(report["by_strategy"]) == {"none", "conventional", "optimized"}
    optimized = report["by_strategy"]["optimized"]["metrics"]
    assert optimized["constraint_violations"]["mean"] == 0
    assert len(report["seeds"]) >= 5

    wind = api.get("/api/strategies/comparison?tag=wind_shift")
    assert wind.status_code == 200
    assert wind.json()["wind_shift"] is not None
    assert api.get("/api/strategies/comparison?tag=missing").status_code == 404

    replay = api.get(
        "/api/strategies/replay?cutoff_step=42&seed=2026&horizon_steps=3"
        "&strategies=conventional,optimized&wind_shift=false"
    )
    assert replay.status_code == 200
    payload = replay.json()
    assert payload["seed"] == 2026
    assert [run["strategy"] for run in payload["runs"]] == ["conventional", "optimized"]
    for run in payload["runs"]:
        assert len(run["trace"]) == 4
        assert len(run["trace"][0]["active"]) == 4096

    bad = api.get("/api/strategies/replay?strategies=oracle")
    assert bad.status_code == 422


def test_adaption_status_is_truthful(api) -> None:
    response = api.get("/api/adaption/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["offline_core_unaffected"] is True
    assert payload["status"] in {"blocked", "completed"}
    if payload["status"] == "blocked":
        assert payload["completed_experiments"] == 0
        assert payload["reason"]
    else:
        assert payload["completed_experiments"] > 0
    assert isinstance(payload["runs"], list)


def test_reports_and_exports(api) -> None:
    reports = api.get("/api/reports")
    assert reports.status_code == 200
    filenames = {item["filename"] for item in reports.json()["reports"]}
    assert filenames and all(name.endswith(".md") for name in filenames)
    chosen = sorted(filenames)[0]
    document = api.get(f"/api/reports/{chosen}")
    assert document.status_code == 200
    assert document.json()["filename"] == chosen
    assert document.json()["markdown"].strip()

    schema = api.get("/api/exports/schema")
    assert schema.status_code == 200
    schema_payload = schema.json()
    assert schema_payload["schema_version"].startswith("provisional")
    assert schema_payload["columns"]

    blind = api.get("/api/exports/blind.csv")
    assert blind.status_code == 200
    assert blind.headers["content-type"].startswith("text/csv")
    lines = blind.text.strip().splitlines()
    assert len(lines) == 40961
    assert lines[0].startswith("scenario_id,cutoff_step,cell_id")

    benchmark_json = api.get("/api/exports/benchmark/nominal.json")
    assert benchmark_json.status_code == 200
    assert benchmark_json.json()["tag"] == "nominal"
    benchmark_csv = api.get("/api/exports/benchmark/nominal.csv")
    assert benchmark_csv.status_code == 200
    assert len(benchmark_csv.text.strip().splitlines()) >= 11
    assert api.get("/api/exports/benchmark/nominal.txt").status_code == 422


def test_evaluation_verification_and_package(api) -> None:
    center = api.get("/api/evaluation/center")
    assert center.status_code == 200
    payload = center.json()
    verification = payload["verification"]
    assert verification["status"] == "ok", verification["failed_required_checks"]
    assert payload["model_validation"]["protocol"]["method"] == "rolling_origin"
    assert (
        payload["model_validation"]["targets"]["burning_now"]["inspected_checkpoint_66"]["roc_auc"]
        >= 0.5
    )
    assert payload["blind_export"]["exists"] is True
    assert payload["blind_export"]["sidecar_exists"] is True
    assert set(payload["benchmarks"]) == {"nominal", "wind_shift"}

    refreshed = api.get("/api/evaluation/verification?refresh=true")
    assert refreshed.status_code == 200
    check_ids = {check["id"] for check in refreshed.json()["checks"]}
    for required_check in (
        "data_integrity",
        "model_artifact",
        "physics_fusion",
        "blind_export",
        "strategy_benchmarks",
        "resource_constraints",
        "future_leakage",
        "offline_readiness",
        "adaption_ai",
    ):
        assert required_check in check_ids
    adaption_check = next(
        check for check in refreshed.json()["checks"] if check["id"] == "adaption_ai"
    )
    assert adaption_check["required"] is False
    assert adaption_check["status"] in {"blocked", "pass"}

    built = api.post("/api/exports/package")
    assert built.status_code == 200
    manifest = built.json()
    assert manifest["verification_status"] == "ok"
    assert manifest["file_count"] > 5
    submission = api.get("/api/submission")
    assert submission.status_code == 200
    submission_payload = submission.json()
    assert submission_payload["package_ready"] is True
    assert submission_payload["manifest"]["verification_status"] == "ok"
    assert submission_payload["blind_export"]["exists"] is True
    bundle = api.get("/api/exports/package")
    assert bundle.status_code == 200
    assert bundle.headers["content-type"] in {"application/zip", "application/octet-stream"}
    assert len(bundle.content) > 1000
