"""Bounded background simulation jobs with progress, cancellation, and caching."""

from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fireline.intelligence.benchmark import run_strategy
from fireline.intelligence.simulation import SimulationCancelled


class JobCancelled(RuntimeError):
    """Internal signal used to abort a cancelled simulation."""


@dataclass
class SimulationJob:
    job_id: str
    config: dict[str, Any]
    status: str = "queued"
    progress: float = 0.0
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    error: str | None = None
    result: dict[str, Any] | None = None
    from_cache: bool = False
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)

    def public(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "job_id": self.job_id,
            "config": self.config,
            "status": self.status,
            "progress": round(self.progress, 1),
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "error": self.error,
            "from_cache": self.from_cache,
        }
        if self.result is not None:
            payload["result"] = {key: value for key, value in self.result.items() if key != "trace"}
            payload["trace_available"] = bool(self.result.get("trace"))
        return payload


class JobManager:
    """Runs simulations in a small thread pool and remembers recent jobs."""

    def __init__(self, project_root: Path, max_workers: int = 2, max_jobs: int = 24):
        self.project_root = project_root.resolve()
        self.executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="fireline-sim"
        )
        self.max_jobs = max_jobs
        self._jobs: OrderedDict[str, SimulationJob] = OrderedDict()
        self._cache: OrderedDict[str, SimulationJob] = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def cache_key(config: dict[str, Any]) -> str:
        canonical = json.dumps(config, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    def submit(self, config: dict[str, Any]) -> SimulationJob:
        key = self.cache_key(config)
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None and cached.status == "completed" and cached.result is not None:
                job = SimulationJob(
                    job_id=uuid.uuid4().hex[:12],
                    config=config,
                    status="completed",
                    progress=100.0,
                    started_at=time.time(),
                    finished_at=time.time(),
                    result=cached.result,
                    from_cache=True,
                )
                self._remember_locked(job)
                return job
            job = SimulationJob(job_id=uuid.uuid4().hex[:12], config=config)
            self._remember_locked(job)
        self.executor.submit(self._run, job, key)
        return job

    def _remember_locked(self, job: SimulationJob) -> None:
        self._jobs[job.job_id] = job
        while len(self._jobs) > self.max_jobs:
            _, expired = self._jobs.popitem(last=False)
            if expired.status == "running":
                expired.cancel_event.set()

    def _run(self, job: SimulationJob, key: str) -> None:
        job.status = "running"
        job.started_at = time.time()
        config = job.config

        def progress(step: int, total: int) -> None:
            if job.cancel_event.is_set():
                raise JobCancelled
            job.progress = max(0.0, min(99.0, step / max(total, 1) * 100.0))

        try:
            result = run_strategy(
                self.project_root,
                scenario_id=config["scenario_id"],
                cutoff_step=int(config["cutoff_step"]),
                strategy=config["strategy"],
                seed=int(config["seed"]),
                horizon_steps=int(config["horizon_steps"]),
                initial_mode=config["initial_mode"],
                weather_source=config["weather_source"],
                wind_shift=config.get("wind_shift"),
                blackout_sources=config.get("blackout_sources") or None,
                blackout_window=tuple(config["blackout_window"])
                if config.get("blackout_window")
                else None,
                record_trace=bool(config.get("record_trace", True)),
                progress_callback=progress,
            )
            with self._lock:
                if job.cancel_event.is_set():
                    raise JobCancelled
                self._cache[key] = SimulationJob(
                    job_id="cache",
                    config=config,
                    status="completed",
                    progress=100.0,
                    result=result,
                )
                while len(self._cache) > 16:
                    self._cache.popitem(last=False)
                job.result = result
                job.progress = 100.0
                job.status = "completed"
                job.finished_at = time.time()
        except (JobCancelled, SimulationCancelled):
            job.status = "cancelled"
            job.error = "Simulation cancelled by user."
            job.finished_at = time.time()
        except Exception as exc:  # noqa: BLE001 - structured error stored for the client
            job.status = "failed"
            job.error = f"{type(exc).__name__}: {exc}"
            job.finished_at = time.time()

    def get(self, job_id: str) -> SimulationJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            jobs = list(self._jobs.values())[::-1]
        return [
            {
                "job_id": job.job_id,
                "status": job.status,
                "progress": round(job.progress, 1),
                "strategy": job.config.get("strategy"),
                "scenario_id": job.config.get("scenario_id"),
                "cutoff_step": job.config.get("cutoff_step"),
                "seed": job.config.get("seed"),
                "created_at": job.created_at,
            }
            for job in jobs
        ]

    def cancel(self, job_id: str) -> SimulationJob | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job.status in {"queued", "running"}:
                job.cancel_event.set()
            return job

    def shutdown(self) -> None:
        for job in list(self._jobs.values()):
            job.cancel_event.set()
        self.executor.shutdown(wait=False, cancel_futures=True)
