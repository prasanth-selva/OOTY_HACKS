"""Simulation trace decoding and synchronized strategy replay."""

from __future__ import annotations

import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

import numpy as np

from fireline.intelligence.benchmark import run_strategy

REPLAY_CACHE_SIZE = 12
_replay_cache: OrderedDict[str, Any] = OrderedDict()
_replay_lock = threading.Lock()


def decode_trace(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Decode compact trace bytes into JSON-friendly step payloads."""
    steps: list[dict[str, Any]] = []
    for entry in result.get("trace") or []:
        active = np.frombuffer(entry["active"], dtype=np.uint8)
        burned = np.frombuffer(entry["burned"], dtype=np.uint8)
        suppression = np.frombuffer(entry["suppression"], dtype=np.float32)
        steps.append(
            {
                "step": int(entry["step"]),
                "active": active.tolist(),
                "burned": burned.tolist(),
                "suppression": [round(float(value), 2) for value in suppression],
                "metrics": entry.get("record", {}),
                "units": entry.get("units", []),
            }
        )
    return steps


def strategy_replay(
    project_root: Path,
    cutoff_step: int,
    seed: int,
    strategies: tuple[str, ...] = ("conventional", "optimized"),
    horizon_steps: int = 30,
    wind_shift: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run multiple strategies with identical conditions and full replay traces."""
    key = f"{project_root}|{cutoff_step}|{seed}|{','.join(strategies)}|{horizon_steps}|{wind_shift}"
    with _replay_lock:
        cached = _replay_cache.get(key)
        if cached is not None:
            _replay_cache.move_to_end(key)
            return cached
    runs: list[dict[str, Any]] = []
    for strategy in strategies:
        result = run_strategy(
            project_root,
            scenario_id="CAL01",
            cutoff_step=cutoff_step,
            strategy=strategy,
            seed=seed,
            horizon_steps=horizon_steps,
            initial_mode="truth",
            weather_source="reference",
            wind_shift=wind_shift,
            record_trace=True,
        )
        summary = {
            fundamental: value
            for fundamental, value in result.items()
            if fundamental not in {"trace", "steps", "weather", "units"}
        }
        runs.append(
            {
                "strategy": strategy,
                "summary": summary,
                "final_units": result["units"],
                "steps": result["steps"],
                "weather": result["weather"],
                "trace": decode_trace(result),
            }
        )
    payload = {
        "cutoff_step": cutoff_step,
        "seed": seed,
        "horizon_steps": horizon_steps,
        "wind_shift": wind_shift,
        "common_random_numbers": True,
        "runs": runs,
    }
    with _replay_lock:
        _replay_cache[key] = payload
        while len(_replay_cache) > REPLAY_CACHE_SIZE:
            _replay_cache.popitem(last=False)
    return payload


def job_trace(job_result: dict[str, Any]) -> list[dict[str, Any]]:
    return decode_trace(job_result)
