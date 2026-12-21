"""Shared 64 x 64 grid, terrain fields, and availability-safe weather series.

Coordinate convention (validated from the supplied terrain table):
    cell index = row * 64 + column, where column = x_m / 100 and row = y_m / 100.
    x grows east, y grows north. cell_id is ``C`` plus a zero-padded four-digit index.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

GRID_SIZE = 64
CELL_COUNT = GRID_SIZE * GRID_SIZE
CELL_SIZE_M = 100.0
STEP_MINUTES = 10
STEPS_PER_HOUR = 6
DIAGONAL_M = CELL_SIZE_M * float(np.sqrt(2.0))

# Land-cover multipliers on ignition probability. Rock is unburnable.
LAND_COVER_FACTOR = {"forest": 1.0, "shrub": 0.92, "grass": 1.12, "rock": 0.0}
DEFAULT_FUEL_DENSITY = 0.54
DEFAULT_FUEL_MOISTURE = 0.25


class WorldError(ValueError):
    """Raised when terrain or weather inputs cannot define a valid world."""


@dataclass(frozen=True)
class TerrainFields:
    """Static terrain arrays in canonical cell-index order (0..4095)."""

    cell_ids: tuple[str, ...]
    elevation_m: np.ndarray
    slope_deg: np.ndarray
    fuel_density: np.ndarray
    fuel_moisture: np.ndarray
    land_cover: np.ndarray
    burnable: np.ndarray
    fuel_factor: np.ndarray
    travel_cost_factor: np.ndarray

    @property
    def rows(self) -> np.ndarray:
        return (np.arange(CELL_COUNT) // GRID_SIZE).astype(np.int32)

    @property
    def cols(self) -> np.ndarray:
        return (np.arange(CELL_COUNT) % GRID_SIZE).astype(np.int32)


@dataclass(frozen=True)
class WeatherStep:
    wind_speed_ms: float
    wind_from_deg: float
    temp_c: float
    humidity_fraction: float

    @property
    def wind_toward_east(self) -> float:
        return -self.wind_speed_ms * float(np.sin(np.deg2rad(self.wind_from_deg)))

    @property
    def wind_toward_north(self) -> float:
        return -self.wind_speed_ms * float(np.cos(np.deg2rad(self.wind_from_deg)))


DEFAULT_WEATHER = WeatherStep(
    wind_speed_ms=6.5, wind_from_deg=90.0, temp_c=23.0, humidity_fraction=0.45
)


def cell_id(index: int) -> str:
    if not 0 <= index < CELL_COUNT:
        raise WorldError(f"cell index {index} is outside 0..{CELL_COUNT - 1}")
    return f"C{index:04d}"


def cell_index(value: str | int) -> int:
    if isinstance(value, int | np.integer):
        index = int(value)
    else:
        text = str(value).strip()
        if not text.startswith("C") or not text[1:].isdigit():
            raise WorldError(f"invalid cell id: {value!r}")
        index = int(text[1:])
    if not 0 <= index < CELL_COUNT:
        raise WorldError(f"cell index {index} is outside 0..{CELL_COUNT - 1}")
    return index


def neighbor_offsets() -> tuple[tuple[int, int, float], ...]:
    """Return (delta_row, delta_col, distance_m) for the eight grid neighbors."""
    offsets = []
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            offsets.append((dr, dc, DIAGONAL_M if dr and dc else CELL_SIZE_M))
    return tuple(offsets)


def _fill(values: np.ndarray, fallback: float) -> np.ndarray:
    result = values.astype(float).copy()
    missing = ~np.isfinite(result)
    if missing.any():
        result[missing] = fallback
    return result


def terrain_from_frame(terrain: pd.DataFrame) -> TerrainFields:
    required = {
        "cell_id",
        "x_m",
        "y_m",
        "elevation",
        "fuel_density",
        "fuel_moisture",
        "land_cover",
    }
    missing = sorted(required - set(terrain.columns))
    if missing:
        raise WorldError(f"terrain is missing columns {missing}")
    if len(terrain) != CELL_COUNT:
        raise WorldError("terrain must contain exactly 4,096 rows")
    ordered = terrain.assign(
        _index=terrain["cell_id"].map(cell_index),
    ).sort_values("_index")
    if ordered["_index"].tolist() != list(range(CELL_COUNT)):
        raise WorldError("terrain must cover cell indices 0..4095")
    expected_x = (ordered["_index"].to_numpy() % GRID_SIZE) * CELL_SIZE_M
    expected_y = (ordered["_index"].to_numpy() // GRID_SIZE) * CELL_SIZE_M
    if not np.array_equal(ordered["x_m"].to_numpy(dtype=float), expected_x):
        raise WorldError("terrain x_m does not align with the 64 x 64 grid")
    if not np.array_equal(ordered["y_m"].to_numpy(dtype=float), expected_y):
        raise WorldError("terrain y_m does not align with the 64 x 64 grid")

    elevation = _fill(ordered["elevation"].to_numpy(dtype=float), float("nan"))
    if not np.isfinite(elevation).all():
        elevation = _fill(elevation, float(np.nanmedian(elevation)))
    fuel = _fill(ordered["fuel_density"].to_numpy(dtype=float), DEFAULT_FUEL_DENSITY)
    moisture = _fill(ordered["fuel_moisture"].to_numpy(dtype=float), DEFAULT_FUEL_MOISTURE)
    land_cover = ordered["land_cover"].astype(str).to_numpy()

    elevation_grid = elevation.reshape(GRID_SIZE, GRID_SIZE)
    d_elev_dy, d_elev_dx = np.gradient(elevation_grid, CELL_SIZE_M)
    slope_deg = np.degrees(np.arctan(np.hypot(d_elev_dx, d_elev_dy))).ravel()
    burnable = land_cover != "rock"
    fuel_factor = np.array(
        [LAND_COVER_FACTOR.get(str(cover), 1.0) for cover in land_cover], dtype=float
    )
    travel_factor = (1.0 + 0.025 * slope_deg + np.where(land_cover == "rock", 2.5, 0.0)).astype(
        float
    )
    return TerrainFields(
        cell_ids=tuple(ordered["cell_id"].astype(str)),
        elevation_m=elevation,
        slope_deg=slope_deg.astype(float),
        fuel_density=fuel.clip(0.0, 1.0),
        fuel_moisture=moisture.clip(0.0, 1.0),
        land_cover=land_cover,
        burnable=burnable,
        fuel_factor=fuel_factor,
        travel_cost_factor=travel_factor,
    )


def load_terrain_fields(project_root: Path) -> TerrainFields:
    processed = Path(project_root).resolve() / "datasets" / "processed"
    path = processed / "core_reference__terrain.parquet"
    if not path.is_file():
        raise FileNotFoundError("run `fireline prepare` first: terrain table is missing")
    return terrain_from_frame(pd.read_parquet(path))


def _weather_from_vectors(
    wind_speed: float,
    wind_from_deg: float,
    temp_c: float,
    humidity_fraction: float,
) -> WeatherStep:
    return WeatherStep(
        wind_speed_ms=float(wind_speed),
        wind_from_deg=float(wind_from_deg) % 360.0,
        temp_c=float(temp_c),
        humidity_fraction=float(np.clip(humidity_fraction, 0.0, 1.0)),
    )


def reference_weather_series(
    project_root: Path, start_step: int, horizon_steps: int
) -> list[WeatherStep]:
    """Build a weather series from the supplied hourly reference weather stations.

    Each simulation step is 10 minutes. The reference stations are hourly; the hour for a step
    is ``(step // 6) % 24``. Wind direction is averaged as a vector, never as a linear angle.
    """
    path = (
        Path(project_root).resolve() / "datasets" / "processed" / "core_reference__weather.parquet"
    )
    if not path.is_file():
        raise FileNotFoundError("run `fireline prepare` first: weather table is missing")
    weather = pd.read_parquet(path)
    weather = weather.dropna(subset=["wind_speed", "wind_from_deg", "temp_c", "humidity_pct"])
    by_hour = {int(hour): group for hour, group in weather.groupby("hour")}
    series: list[WeatherStep] = []
    for offset in range(horizon_steps):
        hour = (start_step + offset) // STEPS_PER_HOUR % 24
        group = by_hour.get(hour)
        if group is None or group.empty:
            series.append(series[-1] if series else DEFAULT_WEATHER)
            continue
        speed = float(group["wind_speed"].mean())
        angles = np.deg2rad(group["wind_from_deg"].to_numpy(dtype=float))
        sin_mean = float(np.sin(angles).mean())
        cos_mean = float(np.cos(angles).mean())
        direction = float(np.degrees(np.arctan2(sin_mean, cos_mean)) % 360.0)
        series.append(
            _weather_from_vectors(
                speed,
                direction,
                float(group["temp_c"].mean()),
                float(group["humidity_pct"].mean()) / 100.0,
            )
        )
    return series


def packet_weather_series(
    project_root: Path,
    scenario_id: str,
    cutoff_step: int,
    horizon_steps: int,
) -> list[WeatherStep]:
    """Build a persistence weather series from packets available at a checkpoint.

    Only packets with ``available_step <= cutoff_step`` and ``event_step <= cutoff_step`` are
    used. Steps after the checkpoint persist the most recent available weather. This keeps the
    forecast strictly causal.
    """
    path = Path(project_root).resolve() / "datasets" / "processed" / "weather_packets.parquet"
    if not path.is_file():
        raise FileNotFoundError("run `fireline prepare` first: weather packets are missing")
    packets = pd.read_parquet(path)
    mask = (
        packets["scenario_id"].eq(scenario_id)
        & packets["available_step"].le(cutoff_step)
        & packets["event_step"].le(cutoff_step)
    )
    available = packets.loc[mask].copy()
    available = available.dropna(subset=["wind_speed", "wind_from_deg", "temp_c", "humidity_pct"])
    if available.empty:
        return [DEFAULT_WEATHER for _ in range(horizon_steps)]
    latest_by_step: dict[int, WeatherStep] = {}
    for step, group in available.sort_values(["event_step", "available_step", "packet_id"]).groupby(
        "event_step"
    ):
        angles = np.deg2rad(group["wind_from_deg"].to_numpy(dtype=float))
        direction = float(
            np.degrees(np.arctan2(np.sin(angles).mean(), np.cos(angles).mean())) % 360.0
        )
        latest_by_step[int(step)] = _weather_from_vectors(
            float(group["wind_speed"].mean()),
            direction,
            float(group["temp_c"].mean()),
            float(group["humidity_pct"].mean()) / 100.0,
        )
    # Persist the most recent available observation for steps without a new packet.
    known = [step for step in latest_by_step if step <= cutoff_step]
    series: list[WeatherStep] = []
    cursor = min(known) if known else cutoff_step
    for step in range(cutoff_step, cutoff_step + horizon_steps):
        candidates = [known_step for known_step in known if known_step <= step]
        if candidates:
            cursor = max(candidates)
        else:
            cursor = min(known) if known else cutoff_step
        series.append(latest_by_step.get(cursor, DEFAULT_WEATHER))
    return series


def apply_wind_shift(
    series: list[WeatherStep],
    at_offset: int,
    wind_from_deg: float,
    wind_speed_ms: float,
) -> list[WeatherStep]:
    """Return a copy of the series with a sudden wind change from ``at_offset`` onward."""
    if at_offset < 0:
        raise WorldError("wind-shift offset must be non-negative")
    shifted: list[WeatherStep] = []
    for offset, item in enumerate(series):
        if offset >= at_offset:
            shifted.append(
                replace(item, wind_from_deg=wind_from_deg % 360.0, wind_speed_ms=wind_speed_ms)
            )
        else:
            shifted.append(item)
    return shifted
