"""Local-first backend configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    project_root: Path = field(default_factory=lambda: Path.cwd().resolve())
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    )
    max_workers: int = 2
    max_jobs: int = 24
    max_horizon_steps: int = 72
    cache_size: int = 64

    @classmethod
    def from_env(cls) -> Settings:
        defaults = cls()
        root = Path(os.environ.get("FIRELINE_PROJECT_ROOT", Path.cwd())).resolve()
        origins = os.environ.get("FIRELINE_CORS_ORIGINS")
        parsed_origins = (
            tuple(origin.strip() for origin in origins.split(",") if origin.strip())
            if origins
            else defaults.cors_origins
        )
        return cls(
            project_root=root,
            host=os.environ.get("FIRELINE_HOST", "127.0.0.1"),
            port=_env_int("FIRELINE_PORT", 8000),
            cors_origins=parsed_origins,
            max_workers=max(1, min(4, _env_int("FIRELINE_MAX_WORKERS", 2))),
            max_jobs=max(4, min(64, _env_int("FIRELINE_MAX_JOBS", 24))),
        )


settings = Settings.from_env()
