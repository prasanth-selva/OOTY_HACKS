"""Typed request models with strict validation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class WindShift(BaseModel):
    model_config = ConfigDict(extra="forbid")

    at_offset: int = Field(ge=0, le=72)
    wind_from_deg: float = Field(ge=0.0, lt=360.0)
    wind_speed_ms: float = Field(ge=0.0, le=40.0)


class SimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(min_length=3, max_length=16)
    cutoff_step: int = Field(ge=0, le=72)
    strategy: Literal["none", "conventional", "optimized"] = "optimized"
    seed: int = Field(default=2026, ge=0, le=2_147_483_647)
    horizon_steps: int = Field(default=30, ge=1, le=72)
    initial_mode: Literal["truth", "reconstruction"] = "truth"
    weather_source: Literal["reference", "packets"] = "reference"
    wind_shift: WindShift | None = None
    blackout_sources: list[str] = Field(default_factory=list, max_length=4)
    blackout_window: tuple[int, int] | None = None
    record_trace: bool = True

    @field_validator("blackout_sources")
    @classmethod
    def _validate_sources(cls, values: list[str]) -> list[str]:
        allowed = {"DRONE_A", "DRONE_B", "SAT_A", "GROUND_A"}
        invalid = [value for value in values if value not in allowed]
        if invalid:
            raise ValueError(f"unknown sensor sources: {invalid}")
        return values

    @field_validator("blackout_window")
    @classmethod
    def _validate_window(cls, value: tuple[int, int] | None) -> tuple[int, int] | None:
        if value is None:
            return None
        start, end = value
        if start < 0 or end > 72 or start > end:
            raise ValueError("blackout_window must satisfy 0 <= start <= end <= 72")
        return value
