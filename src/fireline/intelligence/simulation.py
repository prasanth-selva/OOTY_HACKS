"""Seeded, vectorized cellular wildfire propagation engine.

The ignition kernel uses coefficients fitted from the supplied
``core_reference/historical_transitions.csv`` table (fuel, moisture, directional slope, wind
component toward the target, and neighbour distance). The per-step probability for a target cell
is the combination of independent neighbour attempts. Active burning, cumulative affected, and
containment are stored separately.

This is a synthetic-benchmark simulator. It is not a validated operational fire-behaviour model.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from fireline.intelligence.world import (
    CELL_COUNT,
    GRID_SIZE,
    TerrainFields,
    WeatherStep,
    neighbor_offsets,
)

# Cell state codes.
UNAFFECTED = 0
ACTIVE = 1
BURNED = 2
UNBURNABLE = 3

STATE_NAMES = {
    UNAFFECTED: "unaffected",
    ACTIVE: "active",
    BURNED: "burned",
    UNBURNABLE: "unburnable",
}

DEFAULT_BURN_DURATION_STEPS = 6
DEFAULT_SPREAD_BIAS = 0.0
DEFAULT_SUPPRESSION_DECAY = 0.12
DEFAULT_SUPPRESSION_STRENGTH = 0.90
DEFAULT_EXTINGUISH_THRESHOLD = 0.55
DEFAULT_ENVIRONMENT_WEIGHT = 1.0


class SimulationError(ValueError):
    """Raised for invalid simulation inputs or violated state invariants."""


class SimulationCancelled(RuntimeError):
    """Raised when a caller cancels a running simulation."""


@dataclass(frozen=True)
class TransitionCalibration:
    """Logistic ignition kernel fitted from supplied historical transitions."""

    intercept: float
    fuel_density: float
    moisture: float
    slope_deg: float
    wind_toward_ms: float
    distance_m: float
    training_rows: int
    training_brier: float
    fit_seconds: float


def fit_transition_calibration(project_root: Path) -> TransitionCalibration:
    """Fit the neighbour ignition kernel on the supplied historical transitions table."""
    start = time.perf_counter()
    path = (
        Path(project_root).resolve()
        / "datasets"
        / "processed"
        / "core_reference__historical_transitions.parquet"
    )
    if not path.is_file():
        raise FileNotFoundError("run `fireline prepare` first: historical transitions are missing")
    frame = pd.read_parquet(path)
    columns = ["fuel_density", "moisture", "slope_deg", "wind_toward_target_ms", "distance_m"]
    target = frame["ignited_next_step"].to_numpy(dtype=int)
    if len(np.unique(target)) != 2:
        raise SimulationError("historical transitions need both outcome classes")
    features = frame[columns].astype(float)
    features = features.fillna(features.median())
    model = LogisticRegression(max_iter=500, random_state=2026).fit(features, target)
    probabilities = model.predict_proba(features)[:, 1]
    return TransitionCalibration(
        intercept=float(model.intercept_[0]),
        fuel_density=float(model.coef_[0][0]),
        moisture=float(model.coef_[0][1]),
        slope_deg=float(model.coef_[0][2]),
        wind_toward_ms=float(model.coef_[0][3]),
        distance_m=float(model.coef_[0][4]),
        training_rows=int(len(frame)),
        training_brier=float(np.mean((probabilities - target) ** 2)),
        fit_seconds=time.perf_counter() - start,
    )


@dataclass
class SimConfig:
    """Numerical and numerical-experiment parameters for one simulation."""

    burn_duration_steps: int = DEFAULT_BURN_DURATION_STEPS
    spread_bias: float = DEFAULT_SPREAD_BIAS
    suppression_decay: float = DEFAULT_SUPPRESSION_DECAY
    suppression_strength: float = DEFAULT_SUPPRESSION_STRENGTH
    extinguish_threshold: float = DEFAULT_EXTINGUISH_THRESHOLD
    environment_weight: float = DEFAULT_ENVIRONMENT_WEIGHT
    seed: int = 2026

    def validate(self) -> None:
        if not 1 <= self.burn_duration_steps <= 24:
            raise SimulationError("burn_duration_steps must be within 1..24")
        if not -6.0 <= self.spread_bias <= 4.0:
            raise SimulationError("spread_bias must be within -6..4")
        if not 0.0 <= self.suppression_decay <= 1.0:
            raise SimulationError("suppression_decay must be within 0..1")
        if not 0.0 <= self.suppression_strength <= 1.0:
            raise SimulationError("suppression_strength must be within 0..1")
        if not 0.0 <= self.environment_weight <= 2.0:
            raise SimulationError("environment_weight must be within 0..2")


@dataclass
class FireState:
    """Mutable grid state for one simulation member."""

    status: np.ndarray
    active_age: np.ndarray
    suppression: np.ndarray

    @classmethod
    def create(
        cls,
        fields: TerrainFields,
        active: np.ndarray | None = None,
        affected: np.ndarray | None = None,
        active_age: np.ndarray | None = None,
    ) -> FireState:
        active_mask = (
            np.zeros(CELL_COUNT, dtype=bool)
            if active is None
            else np.asarray(active, dtype=bool).copy()
        )
        affected_mask = (
            active_mask.copy()
            if affected is None
            else (np.asarray(affected, dtype=bool) | active_mask).copy()
        )
        if active_mask.shape != (CELL_COUNT,) or affected_mask.shape != (CELL_COUNT,):
            raise SimulationError("fire state masks must contain 4,096 cells")
        if (active_mask & ~affected_mask).any():
            raise SimulationError("active burning must also be cumulatively affected")
        status = np.where(fields.burnable, UNAFFECTED, UNBURNABLE).astype(np.int8)
        status[affected_mask & fields.burnable] = BURNED
        status[active_mask & fields.burnable] = ACTIVE
        ages = np.zeros(CELL_COUNT, dtype=np.int16)
        if active_age is not None:
            ages[active_mask & fields.burnable] = np.asarray(active_age, dtype=np.int16)[
                active_mask & fields.burnable
            ]
        else:
            ages[status == ACTIVE] = 1
        return cls(status=status, active_age=ages, suppression=np.zeros(CELL_COUNT, dtype=float))

    @property
    def active(self) -> np.ndarray:
        return self.status == ACTIVE

    @property
    def affected(self) -> np.ndarray:
        return (self.status == ACTIVE) | (self.status == BURNED)

    @property
    def unburnable(self) -> np.ndarray:
        return self.status == UNBURNABLE

    def copy(self) -> FireState:
        return FireState(self.status.copy(), self.active_age.copy(), self.suppression.copy())


@dataclass
class StepRecord:
    step: int
    active_cells: int
    burned_cells: int
    affected_cells: int
    newly_affected: int
    suppressed_cells: int
    wind_speed_ms: float
    wind_from_deg: float
    temp_c: float
    humidity_fraction: float
    mean_active_probability: float | None = None


@dataclass
class SimulationResult:
    scenario_id: str
    cutoff_step: int
    strategy: str
    seed: int
    horizon_steps: int
    steps: list[StepRecord]
    initial_active: int
    initial_affected: int
    final_active: int
    final_affected: int
    newly_affected: int
    containment_step: int | None
    peak_active: int
    elapsed_seconds: float
    trace: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_summary(self) -> dict[str, Any]:
        final_burnable = sum(
            1 for record in self.steps[-1:] for _ in [0]
        )  # placeholder overwritten by caller if needed
        del final_burnable
        return {
            "scenario_id": self.scenario_id,
            "cutoff_step": self.cutoff_step,
            "strategy": self.strategy,
            "seed": self.seed,
            "horizon_steps": self.horizon_steps,
            "initial_active": self.initial_active,
            "initial_affected": self.initial_affected,
            "final_active": self.final_active,
            "final_affected": self.final_affected,
            "newly_affected": self.newly_affected,
            "containment_step": self.containment_step,
            "peak_active": self.peak_active,
            "elapsed_seconds": self.elapsed_seconds,
            "metadata": self.metadata,
        }


class FireSimulator:
    """Deterministic seeded cellular simulator with optional suppression fields."""

    def __init__(
        self,
        fields: TerrainFields,
        calibration: TransitionCalibration,
        config: SimConfig | None = None,
    ) -> None:
        self.fields = fields
        self.calibration = calibration
        self.config = config or SimConfig()
        self.config.validate()
        self._rows = fields.rows
        self._cols = fields.cols
        self._neighbors = neighbor_offsets()
        # Precompute directional geometry for each of the 8 spread directions.
        self._geometry: list[dict[str, Any]] = []
        for dr, dc, distance in self._neighbors:
            unit_east = dc / (2**0.5 if dr and dc else 1.0)
            unit_north = dr / (2**0.5 if dr and dc else 1.0)
            source_rows = np.arange(max(0, -dr), GRID_SIZE - max(0, dr))
            source_cols = np.arange(max(0, -dc), GRID_SIZE - max(0, dc))
            src = (source_rows[:, None] * GRID_SIZE + source_cols[None, :]).ravel()
            tgt = ((source_rows + dr)[:, None] * GRID_SIZE + (source_cols + dc)[None, :]).ravel()
            if len(src) != len(tgt):
                raise SimulationError("neighbour geometry mismatch")
            self._geometry.append(
                {
                    "dr": dr,
                    "dc": dc,
                    "distance": distance,
                    "ex": unit_east,
                    "ey": unit_north,
                    "src": src,
                    "tgt": tgt,
                }
            )

    # ------------------------------------------------------------------ spread kernel
    def _directional_slope_deg(self, ground: np.ndarray) -> np.ndarray:
        return np.degrees(np.arctan2(ground, 1.0)).astype(float)

    def ignition_probability(
        self,
        active: np.ndarray,
        suppression: np.ndarray,
        weather: WeatherStep,
    ) -> np.ndarray:
        """Probability that each currently unaffected cell ignites in the next step."""
        fields = self.fields
        cal = self.calibration
        survival = np.ones(CELL_COUNT, dtype=float)
        distance_m = np.array([item["distance"] for item in self._geometry], dtype=float)
        elevation = fields.elevation_m
        fuel = fields.fuel_density
        moisture = fields.fuel_moisture
        env = 1.0
        if self.config.environment_weight > 0:
            humidity = float(np.clip(1.18 - 0.55 * weather.humidity_fraction, 0.55, 1.35))
            temperature = float(np.clip(0.82 + 0.012 * (weather.temp_c - 20.0), 0.6, 1.35))
            env = 1.0 + self.config.environment_weight * (humidity * temperature - 1.0)
        for index, geom in enumerate(self._geometry):
            src = geom["src"]
            tgt = geom["tgt"]
            burning = active[src]
            if not burning.any():
                continue
            distance = distance_m[index]
            slope = self._directional_slope_deg((elevation[tgt] - elevation[src]) / distance)
            # Wind velocity component toward the target (positive with the wind).
            tangent_speed = 0.0
            wind_toward = (
                weather.wind_toward_east * geom["ex"] + weather.wind_toward_north * geom["ey"]
            )
            del tangent_speed
            logit = (
                cal.intercept
                + self.config.spread_bias
                + cal.fuel_density * fuel[tgt]
                + cal.moisture * moisture[tgt]
                + cal.slope_deg * slope
                + cal.wind_toward_ms * wind_toward
                + cal.distance_m * distance
            )
            neighbour_probability = np.where(
                burning,
                np.clip(1.0 / (1.0 + np.exp(-logit)), 0.0, 1.0),
                0.0,
            )
            # A burning cell can only ignite its neighbour if the neighbour itself can burn.
            neighbour_probability = np.where(fields.burnable[tgt], neighbour_probability, 0.0)
            survival[tgt] *= 1.0 - np.clip(
                neighbour_probability * env * fields.fuel_factor[tgt], 0.0, 1.0
            )
        probability = 1.0 - survival
        retardation = 1.0 - np.clip(suppression, 0.0, 1.0) * self.config.suppression_strength
        probability = probability * retardation
        probability = np.where(fields.burnable, probability, 0.0)
        probability = np.where(active, 0.0, probability)
        return np.clip(probability, 0.0, 1.0)

    # ------------------------------------------------------------------ single step
    def advance(
        self,
        state: FireState,
        weather: WeatherStep,
        rng: np.random.Generator,
        burn_probability: np.ndarray | None = None,
    ) -> int:
        """Advance the state one 10-minute step. Returns the number of newly ignited cells."""
        # A suppressed active cell is extinguished and counted as burned (it was affected).
        extinguished = (state.status == ACTIVE) & (
            state.suppression >= self.config.extinguish_threshold
        )
        if extinguished.any():
            state.status[extinguished] = BURNED
            state.suppression[extinguished] = np.maximum(state.suppression[extinguished], 0.05)
            state.active_age[extinguished] = 0

        probability = (
            burn_probability
            if burn_probability is not None
            else self.ignition_probability(state.active, state.suppression, weather)
        )
        eligible = (state.status == UNAFFECTED) & self.fields.burnable
        draws = rng.random(CELL_COUNT)
        new_active = eligible & (draws < probability)

        # Age active cells; expire cells that have burned for the full duration.
        was_active = state.status == ACTIVE
        state.active_age[was_active] += 1
        expired = was_active & (state.active_age > self.config.burn_duration_steps)
        state.status[expired] = BURNED
        state.active_age[expired] = 0

        state.status[new_active] = ACTIVE
        state.active_age[new_active] = 1

        # Suppression decays slowly; applied containment fades over time.
        state.suppression = np.clip(state.suppression - self.config.suppression_decay, 0.0, 1.0)
        # Newly burned cells retain no suppression requirement but the layer is harmless.
        state.suppression[~state.affected] = np.maximum(state.suppression[~state.affected], 0.0)
        return int(new_active.sum())

    # ------------------------------------------------------------------ probability forecast
    def forecast_probabilities(
        self,
        active_probability: np.ndarray,
        affected_probability: np.ndarray,
        weather_series: list[WeatherStep],
        members: int = 16,
        seed: int = 2026,
        horizon_steps: int = 6,
        suppression: np.ndarray | None = None,
    ) -> dict[str, np.ndarray]:
        """Monte Carlo forecast for the four official BLACKOUT probability targets.

        Returns arrays over 4,096 cells:
        ``active_now``, ``affected_now``, ``new_30m`` (3 steps), ``new_60m`` (6 steps).
        Newly affected means unaffected at the checkpoint and affected within the horizon.
        """
        if horizon_steps < 6:
            raise SimulationError("forecast horizon must cover at least 6 steps (60 minutes)")
        if members < 1:
            raise SimulationError("forecast needs at least one ensemble member")
        active_p = np.clip(np.asarray(active_probability, dtype=float), 0.0, 1.0)
        affected_p = np.clip(np.asarray(affected_probability, dtype=float), 0.0, 1.0)
        affected_p = np.maximum(affected_p, active_p)
        active_p = np.where(self.fields.burnable, active_p, 0.0)
        affected_p = np.where(self.fields.burnable, affected_p, 0.0)
        active_p = np.minimum(active_p, affected_p)
        member_rng = np.random.default_rng(seed)
        active_now = np.zeros(CELL_COUNT, dtype=float)
        affected_now = np.zeros(CELL_COUNT, dtype=float)
        newly_30 = np.zeros(CELL_COUNT, dtype=float)
        newly_60 = np.zeros(CELL_COUNT, dtype=float)
        for _ in range(members):
            affected_mask = member_rng.random(CELL_COUNT) < affected_p
            conditional_active = np.divide(
                active_p, affected_p, out=np.zeros(CELL_COUNT), where=affected_p > 0
            )
            active_mask = affected_mask & (member_rng.random(CELL_COUNT) < conditional_active)
            state = FireState.create(self.fields, active=active_mask, affected=affected_mask)
            if suppression is not None:
                state.suppression = np.asarray(suppression, dtype=float).copy()
            active_now += active_mask
            affected_now += affected_mask
            baseline_affected = state.affected.copy()
            became_new = np.zeros(CELL_COUNT, dtype=bool)
            for offset in range(1, horizon_steps + 1):
                weather = weather_series[min(offset - 1, len(weather_series) - 1)]
                self.advance(state, weather, member_rng)
                if offset == 3:
                    became_new |= state.affected & ~baseline_affected
                    newly_30 += became_new
                if offset == 6:
                    became_new |= state.affected & ~baseline_affected
                    newly_60 += became_new
        active_now /= members
        affected_now /= members
        newly_30 = np.minimum(newly_30 / members, 1.0 - affected_now)
        newly_60 = np.minimum(np.maximum(newly_60 / members, newly_30), 1.0 - affected_now)
        active_now = np.minimum(active_now, affected_now)
        return {
            "active_now": np.clip(active_now, 0.0, 1.0),
            "affected_now": np.clip(affected_now, 0.0, 1.0),
            "new_30m": np.clip(newly_30, 0.0, 1.0),
            "new_60m": np.clip(newly_60, 0.0, 1.0),
        }


def initial_state_from_truth(
    fields: TerrainFields, truth: pd.DataFrame, cutoff_step: int
) -> tuple[np.ndarray, np.ndarray]:
    """Build CAL01 initial masks from authorised labelled truth at one checkpoint."""
    subset = truth.loc[truth["cutoff_step"].eq(cutoff_step)]
    if len(subset) != CELL_COUNT:
        raise SimulationError("truth must cover all 4,096 cells at the requested checkpoint")
    ordered = subset.assign(_index=subset["cell_id"].str[1:].astype(int)).sort_values("_index")
    active = ordered["burning_now"].to_numpy(dtype=int).astype(bool)
    affected = ordered["affected_now"].to_numpy(dtype=int).astype(bool)
    return active & fields.burnable, affected & fields.burnable


def sample_initial_state_from_reconstruction(
    fields: TerrainFields,
    active_probability: np.ndarray,
    affected_probability: np.ndarray,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray]:
    """Sample binary state masks from reconstructed per-cell probabilities."""
    affected_p = np.clip(np.asarray(affected_probability, dtype=float), 0.0, 1.0)
    active_p = np.clip(np.asarray(active_probability, dtype=float), 0.0, 1.0)
    active_p = np.minimum(active_p, affected_p)
    affected = rng.random(CELL_COUNT) < affected_p
    conditional = np.divide(active_p, affected_p, out=np.zeros(CELL_COUNT), where=affected_p > 0)
    active = affected & (rng.random(CELL_COUNT) < conditional)
    return active & fields.burnable, affected & fields.burnable


def run_simulation(
    fields: TerrainFields,
    calibration: TransitionCalibration,
    active: np.ndarray,
    affected: np.ndarray,
    weather_series: list[WeatherStep],
    horizon_steps: int = 36,
    config: SimConfig | None = None,
    unit_manager: Any | None = None,
    planner: Any | None = None,
    scenario_id: str = "CAL01",
    cutoff_step: int = 0,
    strategy: str = "none",
    risk_provider: Any | None = None,
    record_trace: bool = True,
    progress_callback: Any | None = None,
) -> tuple[SimulationResult, FireState]:
    """Run one deterministic seeded simulation with optional firefighting agents."""
    if horizon_steps < 1:
        raise SimulationError("horizon_steps must be positive")
    if not weather_series:
        raise SimulationError("weather series must not be empty")
    config = config or SimConfig()
    rng = np.random.default_rng(config.seed)
    state = FireState.create(fields, active=active, affected=affected)
    simulator = FireSimulator(fields, calibration, config)
    if unit_manager is not None:
        unit_manager.reset()
    initial_active = int(state.active.sum())
    initial_affected = int(state.affected.sum())
    initial_affected_mask = state.affected.copy()
    steps: list[StepRecord] = []
    trace: list[dict[str, Any]] = []
    containment_step: int | None = None
    peak_active = initial_active
    start = time.perf_counter()
    if record_trace:
        initial_weather = weather_series[0]
        trace.append(
            {
                "step": 0,
                "active": (state.status == ACTIVE).astype(np.uint8).tobytes(),
                "burned": (state.status == BURNED).astype(np.uint8).tobytes(),
                "suppression": np.round(state.suppression, 2).astype(np.float32).tobytes(),
                "record": {
                    "step": 0,
                    "active_cells": initial_active,
                    "burned_cells": int((state.status == BURNED).sum()),
                    "affected_cells": initial_affected,
                    "newly_affected": 0,
                    "suppressed_cells": 0,
                    "wind_speed_ms": initial_weather.wind_speed_ms,
                    "wind_from_deg": initial_weather.wind_from_deg,
                    "temp_c": initial_weather.temp_c,
                    "humidity_fraction": initial_weather.humidity_fraction,
                },
                "units": unit_manager.summaries() if unit_manager is not None else [],
            }
        )

    for step in range(1, horizon_steps + 1):
        if progress_callback is not None:
            progress_callback(step - 1, horizon_steps)
        weather = weather_series[min(step - 1, len(weather_series) - 1)]
        if unit_manager is not None and planner is not None:
            risk = None
            uncertainty = None
            if risk_provider is not None:
                risk, uncertainty = risk_provider(step, state, weather)
            actions = planner.plan(
                step=step,
                state=state,
                weather=weather,
                unit_manager=unit_manager,
                risk_map=risk,
                uncertainty=uncertainty,
            )
            unit_manager.apply_assignments(actions, fields, step)
            unit_manager.advance(fields, state, step)
        simulator.advance(state, weather, rng)
        active_count = int(state.active.sum())
        burned_count = int((state.status == BURNED).sum())
        affected_count = int(state.affected.sum())
        if active_count == 0 and containment_step is None:
            containment_step = step
        if containment_step is not None and active_count > 0:
            containment_step = None  # re-ignition is not containment
        peak_active = max(peak_active, active_count)
        newly_total = int((state.affected & ~initial_affected_mask).sum())
        step_record = StepRecord(
            step=step,
            active_cells=active_count,
            burned_cells=burned_count,
            affected_cells=affected_count,
            newly_affected=newly_total,
            suppressed_cells=int((state.suppression > 0.05).sum()),
            wind_speed_ms=weather.wind_speed_ms,
            wind_from_deg=weather.wind_from_deg,
            temp_c=weather.temp_c,
            humidity_fraction=weather.humidity_fraction,
        )
        steps.append(step_record)
        if record_trace:
            trace.append(
                {
                    "step": step,
                    "active": (state.status == ACTIVE).astype(np.uint8).tobytes(),
                    "burned": (state.status == BURNED).astype(np.uint8).tobytes(),
                    "suppression": np.round(state.suppression, 2).astype(np.float32).tobytes(),
                    "record": step_record.__dict__,
                    "units": unit_manager.summaries() if unit_manager is not None else [],
                }
            )
    if progress_callback is not None:
        progress_callback(horizon_steps, horizon_steps)
    elapsed = time.perf_counter() - start
    metadata: dict[str, Any] = {
        "burn_duration_steps": config.burn_duration_steps,
        "spread_bias": config.spread_bias,
        "environment_weight": config.environment_weight,
    }
    if unit_manager is not None:
        metadata["resources"] = unit_manager.metrics()
    result = SimulationResult(
        scenario_id=scenario_id,
        cutoff_step=cutoff_step,
        strategy=strategy,
        seed=config.seed,
        horizon_steps=horizon_steps,
        steps=steps,
        initial_active=initial_active,
        initial_affected=initial_affected,
        final_active=int(state.active.sum()),
        final_affected=int(state.affected.sum()),
        newly_affected=int((state.affected & ~initial_affected_mask).sum()),
        containment_step=containment_step,
        peak_active=peak_active,
        elapsed_seconds=elapsed,
        trace=trace,
        metadata=metadata,
    )
    return result, state
