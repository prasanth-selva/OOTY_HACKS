"""Typed REST and SSE endpoints for the FIRELINE platform."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse

from backend.core.config import settings
from backend.core.jobs import JobManager
from backend.schemas.requests import SimulationRequest
from backend.services.repository import TAG_PATTERN, Repository
from backend.services.simulation_service import decode_trace, strategy_replay

router = APIRouter(prefix="/api")
_repository: Repository | None = None
_jobs: JobManager | None = None


def get_repository() -> Repository:
    global _repository
    if _repository is None:
        _repository = Repository(settings.project_root, settings.cache_size)
    return _repository


def get_jobs() -> JobManager:
    global _jobs
    if _jobs is None:
        _jobs = JobManager(
            settings.project_root,
            max_workers=settings.max_workers,
            max_jobs=settings.max_jobs,
        )
    return _jobs


def shutdown_services() -> None:
    global _jobs
    if _jobs is not None:
        _jobs.shutdown()
        _jobs = None


def _not_found(message: str) -> HTTPException:
    return HTTPException(status_code=404, detail={"code": "not_found", "message": message})


def _conflict(message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": "not_ready", "message": message})


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": "invalid_request", "message": message})


def _safe_file(path: Path, root: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(root.resolve()) or not resolved.is_file():
        raise _not_found("artifact not found")
    return resolved


# ---------------------------------------------------------------------- system
@router.get("/health")
def health() -> dict[str, Any]:
    return get_repository().health()


@router.get("/terrain")
def terrain() -> dict[str, Any]:
    try:
        return get_repository().terrain_payload()
    except (FileNotFoundError, ValueError) as exc:
        raise _conflict(str(exc)) from exc


# ---------------------------------------------------------------------- datasets
@router.get("/datasets/{report_name}")
def dataset_report(
    report_name: str,
) -> dict[str, Any]:
    try:
        return get_repository().dataset_report(report_name)
    except KeyError as exc:
        raise _not_found(str(exc)) from exc
    except FileNotFoundError as exc:
        raise _conflict(str(exc)) from exc


# ---------------------------------------------------------------------- scenarios
@router.get("/scenarios")
def scenarios() -> dict[str, Any]:
    return get_repository().scenarios()


@router.get("/scenarios/{scenario_id}/checkpoints")
def scenario_checkpoints(scenario_id: str) -> dict[str, Any]:
    repo = get_repository()
    try:
        repo.require_scenario(scenario_id)
    except KeyError as exc:
        raise _not_found(str(exc)) from exc
    return {"scenario_id": scenario_id, "checkpoints": repo.scenario_checkpoints(scenario_id)}


@router.get("/scenarios/{scenario_id}/sensor-health/{cutoff_step}")
def sensor_health(scenario_id: str, cutoff_step: int) -> dict[str, Any]:
    repo = get_repository()
    try:
        return repo.sensor_health(scenario_id, cutoff_step)
    except KeyError as exc:
        raise _not_found(str(exc)) from exc
    except FileNotFoundError as exc:
        raise _conflict(str(exc)) from exc


# ------------------------------------------------------ blackout, forecast, overview
@router.get("/blackout/{scenario_id}/{cutoff_step}")
def blackout(scenario_id: str, cutoff_step: int) -> dict[str, Any]:
    try:
        return get_repository().blackout_payload(scenario_id, cutoff_step)
    except KeyError as exc:
        raise _not_found(str(exc)) from exc
    except FileNotFoundError as exc:
        raise _conflict(str(exc)) from exc


@router.get("/forecast/{scenario_id}/{cutoff_step}")
def forecast(scenario_id: str, cutoff_step: int) -> dict[str, Any]:
    try:
        return get_repository().forecast_payload(scenario_id, cutoff_step)
    except KeyError as exc:
        raise _not_found(str(exc)) from exc
    except FileNotFoundError as exc:
        raise _conflict(str(exc)) from exc
    except ValueError as exc:
        raise _unprocessable(str(exc)) from exc


@router.get("/overview/{scenario_id}/{cutoff_step}")
def overview(scenario_id: str, cutoff_step: int) -> dict[str, Any]:
    try:
        return get_repository().overview(scenario_id, cutoff_step)
    except KeyError as exc:
        raise _not_found(str(exc)) from exc
    except FileNotFoundError as exc:
        raise _conflict(str(exc)) from exc


# ---------------------------------------------------------------------- models & evaluation
@router.get("/models/metadata")
def model_metadata() -> dict[str, Any]:
    try:
        return get_repository().model_metadata()
    except FileNotFoundError as exc:
        raise _conflict(str(exc)) from exc


@router.get("/evaluation")
def evaluation() -> dict[str, Any]:
    repo = get_repository()
    try:
        return {
            "model_evaluation": repo.model_evaluation(),
            "model_metadata": repo.model_metadata(),
            "physics_fusion": repo.physics_fusion(),
            "benchmark_tags": repo.benchmark_tags(),
        }
    except FileNotFoundError as exc:
        raise _conflict(str(exc)) from exc


@router.get("/evaluation/center")
def evaluation_center() -> dict[str, Any]:
    try:
        return get_repository().evaluation_center()
    except FileNotFoundError as exc:
        raise _conflict(str(exc)) from exc


@router.get("/evaluation/verification")
def evaluation_verification(refresh: bool = Query(default=False)) -> dict[str, Any]:
    repo = get_repository()
    if refresh:
        with repo._lock:  # noqa: SLF001 - explicit cache invalidation for evidence refresh
            repo._cache.pop("verification", None)  # noqa: SLF001
            repo._cache.pop("evaluation_center", None)  # noqa: SLF001
    return repo.verification()


# ---------------------------------------------------------------------- simulations
@router.post("/simulations", status_code=202)
def create_simulation(request: SimulationRequest) -> dict[str, Any]:
    repo = get_repository()
    try:
        repo.require_scenario(request.scenario_id)
        repo.require_checkpoint(request.scenario_id, request.cutoff_step)
    except KeyError as exc:
        raise _not_found(str(exc)) from exc
    if request.initial_mode == "truth" and request.scenario_id != "CAL01":
        raise _unprocessable("truth initialisation is authorised only for CAL01")
    if request.wind_shift is not None and request.wind_shift.at_offset > request.horizon_steps:
        raise _unprocessable("wind shift offset must be within the simulation horizon")
    if request.horizon_steps > settings.max_horizon_steps:
        raise _unprocessable("simulation horizon exceeds the configured limit")
    config = request.model_dump()
    job = get_jobs().submit(config)
    return job.public()


@router.get("/simulations")
def list_simulations() -> dict[str, Any]:
    return {"jobs": get_jobs().list()}


@router.get("/simulations/{job_id}")
def get_simulation(job_id: str) -> dict[str, Any]:
    job = get_jobs().get(job_id)
    if job is None:
        raise _not_found(f"simulation job {job_id} not found")
    return job.public()


@router.post("/simulations/{job_id}/cancel")
def cancel_simulation(job_id: str) -> dict[str, Any]:
    job = get_jobs().cancel(job_id)
    if job is None:
        raise _not_found(f"simulation job {job_id} not found")
    return job.public()


@router.get("/simulations/{job_id}/events")
async def simulation_events(job_id: str, request: Request) -> StreamingResponse:
    manager = get_jobs()
    if manager.get(job_id) is None:
        raise _not_found(f"simulation job {job_id} not found")

    async def stream():
        previous: tuple[str, float] | None = None
        while True:
            if await request.is_disconnected():
                break
            job = manager.get(job_id)
            if job is None:
                break
            public = job.public()
            marker = (public["status"], public["progress"])
            if marker != previous:
                previous = marker
                yield f"event: progress\ndata: {json.dumps(public)}\n\n"
            if public["status"] in {"completed", "failed", "cancelled"}:
                yield f"event: done\ndata: {json.dumps(public)}\n\n"
                break
            await asyncio.sleep(0.2)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/simulations/{job_id}/trace")
def simulation_trace(job_id: str) -> dict[str, Any]:
    job = get_jobs().get(job_id)
    if job is None:
        raise _not_found(f"simulation job {job_id} not found")
    if job.status != "completed" or job.result is None:
        raise _conflict(f"simulation job is {job.status}; trace is available only after completion")
    if not job.result.get("trace"):
        raise _conflict("trace was not recorded for this job")
    return {"job_id": job_id, "steps": decode_trace(job.result)}


# ---------------------------------------------------------------------- strategies
@router.get("/strategies/comparison")
def strategy_comparison(tag: str = Query(default="nominal")) -> dict[str, Any]:
    if not TAG_PATTERN.match(tag):
        raise _unprocessable("invalid benchmark tag")
    try:
        return get_repository().benchmark_report(tag)
    except FileNotFoundError as exc:
        raise _not_found(f"benchmark '{tag}' not found; run `fireline benchmark`") from exc


@router.get("/strategies/replay")
def strategies_replay(
    cutoff_step: int = Query(default=42, ge=0, le=72),
    seed: int = Query(default=2026, ge=0, le=2_147_483_647),
    horizon_steps: int = Query(default=30, ge=1, le=60),
    strategies: str = Query(default="conventional,optimized"),
    wind_shift: bool = Query(default=False),
) -> dict[str, Any]:
    repo = get_repository()
    try:
        repo.require_checkpoint("CAL01", cutoff_step)
    except KeyError as exc:
        raise _not_found(str(exc)) from exc
    parsed = tuple(item.strip() for item in strategies.split(",") if item.strip())
    allowed = {"none", "conventional", "optimized"}
    if not parsed or len(parsed) > 3 or any(item not in allowed for item in parsed):
        raise _unprocessable(
            "strategies must be a comma list drawn from none, conventional, optimized"
        )
    shift = (
        {"at_offset": min(12, horizon_steps - 1), "wind_from_deg": 270.0, "wind_speed_ms": 12.0}
        if wind_shift
        else None
    )
    return strategy_replay(
        repo.root,
        cutoff_step=cutoff_step,
        seed=seed,
        strategies=parsed,
        horizon_steps=horizon_steps,
        wind_shift=shift,
    )


# ---------------------------------------------------------------------- adaption, reports, exports
@router.get("/adaption/status")
def adaption_status() -> dict[str, Any]:
    return get_repository().adaption_status()


@router.get("/reports")
def reports() -> dict[str, Any]:
    return {"reports": get_repository().reports_list()}


@router.get("/reports/{filename}")
def report(filename: str) -> dict[str, Any]:
    try:
        return get_repository().report(filename)
    except KeyError as exc:
        raise _not_found(str(exc)) from exc


@router.get("/exports/schema")
def export_schema() -> dict[str, Any]:
    try:
        return get_repository().submission_schema()
    except FileNotFoundError as exc:
        raise _conflict(str(exc)) from exc


@router.get("/exports/blind.csv")
def export_blind() -> FileResponse:
    repo = get_repository()
    path = _safe_file(repo.root / "outputs" / "blind_predictions_provisional.csv", repo.root)
    return FileResponse(
        path, media_type="text/csv", filename="fireline_blind_predictions_provisional.csv"
    )


@router.get("/exports/benchmark/{tag}.{extension}")
def export_benchmark(tag: str, extension: str) -> FileResponse:
    repo = get_repository()
    if not TAG_PATTERN.match(tag) or extension not in {"json", "csv"}:
        raise _unprocessable("invalid benchmark export request")
    if extension == "json":
        path = repo.root / "outputs" / "benchmarks" / f"benchmark_{tag}.json"
        media = "application/json"
    else:
        path = repo.root / "outputs" / "benchmarks" / f"benchmark_{tag}_runs.csv"
        media = "text/csv"
    resolved = _safe_file(path, repo.root)
    return FileResponse(
        resolved, media_type=media, filename=f"fireline_benchmark_{tag}.{extension}"
    )


@router.post("/exports/package")
def build_package() -> dict[str, Any]:
    from fireline.evaluation import build_submission_package

    repo = get_repository()
    if not (repo.root / "outputs" / "blind_predictions_provisional.csv").is_file():
        raise _conflict("blind prediction export is missing; run `fireline infer`")
    manifest = build_submission_package(repo.root)
    _clear_evidence_cache(repo)
    return manifest


@router.get("/exports/package")
def download_package() -> FileResponse:
    from fireline.evaluation import build_submission_package

    repo = get_repository()
    package = repo.root / "outputs" / "submission" / "FIRELINE_submission_bundle.zip"
    if not package.is_file():
        if not (repo.root / "outputs" / "blind_predictions_provisional.csv").is_file():
            raise _conflict("blind prediction export is missing; run `fireline infer`")
        build_submission_package(repo.root)
        _clear_evidence_cache(repo)
    resolved = _safe_file(package, repo.root)
    return FileResponse(
        resolved, media_type="application/zip", filename="FIRELINE_submission_bundle.zip"
    )


@router.get("/submission")
def submission_info() -> dict[str, Any]:
    repo = get_repository()
    schema = repo.submission_schema()
    manifest_path = repo.root / "outputs" / "submission" / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.is_file() else None
    export_path = repo.root / "outputs" / "blind_predictions_provisional.csv"
    return {
        "schema": schema,
        "manifest": manifest,
        "package_ready": (
            repo.root / "outputs" / "submission" / "FIRELINE_submission_bundle.zip"
        ).is_file(),
        "blind_export": {
            "path": "outputs/blind_predictions_provisional.csv",
            "exists": export_path.is_file(),
            "bytes": export_path.stat().st_size if export_path.is_file() else 0,
            "download_url": "/api/exports/blind.csv",
        },
        "package_download_url": "/api/exports/package",
    }


def _clear_evidence_cache(repo: Repository) -> None:
    with repo._lock:  # noqa: SLF001
        for key in ("verification", "evaluation_center"):
            repo._cache.pop(key, None)  # noqa: SLF001
