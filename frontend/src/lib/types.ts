export type ScenarioId = 'CAL01' | 'BLIND01' | 'BLIND02';
export type Strategy = 'none' | 'conventional' | 'optimized';
export type InitialMode = 'truth' | 'reconstruction';
export type WeatherSource = 'reference' | 'packets';

export interface ScenarioInfo {
  scenario_id: ScenarioId;
  split: string;
  initial_step: number;
  last_truth_step: number;
  initial_ignition_cell: string;
  has_truth: boolean;
  checkpoints: number[];
  horizons_steps: number[];
  checkpoint_minutes: number[];
}

export interface ResourceInfo {
  unit_id: string;
  start_cell: string;
  speed_m_per_min: number;
  capacity_cells: number;
  cooldown_min: number;
  status: string;
}

export interface ScenariosResponse {
  scenarios: ScenarioInfo[];
  resources: ResourceInfo[];
  unit_count: number;
}

export interface TerrainPayload {
  grid_size: number;
  cell_count: number;
  cell_size_m: number;
  step_minutes: number;
  elevation_m: number[];
  slope_deg: number[];
  fuel_density: number[];
  fuel_moisture: number[];
  land_cover: number[];
  land_cover_codes: Record<string, number>;
  burnable: number[];
}

export interface SensorSourceHealth {
  source_id: string;
  packets_available: number;
  cells_covered: number;
  delayed_packets: number;
  mean_delay_steps: number;
  max_delay_steps: number;
  mean_age_steps: number;
  mean_quality_hint: number;
  mean_agreement: number;
  mean_reliability: number;
  share_of_packets: number;
}

export interface SensorHealth {
  scenario_id: string;
  cutoff_step: number;
  overall: {
    available_packets: number;
    delayed_packets: number;
    out_of_order_packets: number;
    conflict_cells: number;
    observed_cells: number;
    stale_cells: number;
    blackout_cells: number;
    median_delay_steps: number;
    max_delay_steps: number;
    mean_quality_hint: number;
    mean_reliability: number;
  };
  sources: SensorSourceHealth[];
  weather: {
    available_packets: number;
    stations_reporting: number;
    delayed_packets: number;
    max_delay_steps: number;
    missing_components: Record<string, number>;
  };
}

export interface WeatherSummary {
  wind_speed_ms: number;
  wind_from_deg: number | null;
  wind_from_sin: number;
  wind_from_cos: number;
  temperature_c: number;
  humidity_fraction: number;
  weather_observation_count: number;
  weather_age_steps: number;
  weather_confidence: number;
}

export interface BlackoutPayload {
  scenario_id: ScenarioId;
  cutoff_step: number;
  cutoff_minute: number;
  grid_size: number;
  cell_count: number;
  weather: WeatherSummary;
  summary: {
    observed_cells: number;
    blackout_cells: number;
    blackout_fraction: number;
    conflict_cells: number;
    active_mass: number;
    affected_mass: number;
    active_cells_above_half: number;
    affected_cells_above_half: number;
    mean_uncertainty: number;
    mean_observation_confidence: number;
    mean_sensor_reliability: number;
    stale_cells: number;
  };
  sensor_health: SensorHealth;
  cells: {
    active_probability: number[];
    affected_probability: number[];
    observation_confidence: number[];
    state_confidence: number[];
    uncertainty: number[];
    sensor_coverage: number[];
    sensor_reliability: number[];
    sensor_conflict: number[];
    thermal_current: number[];
    thermal_peak: number[];
    source_count: number[];
    observation_age_steps: number[];
    neighbor_observation_count: number[];
    blackout_mask: number[];
    conflict_mask: number[];
  };
}

export interface ProbabilityCell {
  cell_index: number;
  cell_id: string;
  probability_new_affected_60m: number;
  probability_new_affected_30m: number;
  probability_cumulative_affected: number;
}

export interface FeatureImportance {
  feature: string;
  coefficient?: number;
  absolute_coefficient?: number;
  feature_importance?: number;
}

export interface ForecastPayload {
  scenario_id: ScenarioId;
  cutoff_step: number;
  cutoff_minute: number;
  in_sample_calibration_scenario: boolean;
  cells: {
    probability_active_burning: number[];
    probability_cumulative_affected: number[];
    probability_new_affected_30m: number[];
    probability_new_affected_60m: number[];
    reconstruction_active: number[];
    reconstruction_affected: number[];
    uncertainty: number[];
    observation_confidence: number[];
    thermal_current: number[];
    thermal_peak: number[];
    observation_age_steps: number[];
    source_count: number[];
    sensor_reliability: number[];
    sensor_conflict: number[];
    state_confidence: number[];
    physics_calibrated_new_30m?: number[];
    physics_calibrated_new_60m?: number[];
    physics_raw_new_30m?: number[];
    physics_raw_new_60m?: number[];
  };
  summary: {
    mean_active_burning: number;
    mean_cumulative_affected: number;
    mean_new_affected_30m: number;
    mean_new_affected_60m: number;
    cells_active_above_half: number;
    cells_affected_above_half: number;
    cells_new_60m_above_10pct: number;
    cells_new_60m_above_20pct: number;
    top_risk_cells: ProbabilityCell[];
  };
  model: {
    model_version: string;
    selected_predictors: Record<string, string>;
    fusion_weights: Record<string, number>;
    feature_schema: string[];
    feature_importance: Record<string, FeatureImportance[]>;
    authorized_training_scenarios: string[];
    fusion_holdout: Record<
      string,
      {
        brier_ml: number;
        brier_fused: number;
        brier_physics_calibrated: number;
        pr_auc_fused: number;
        roc_auc_fused: number;
        physics_weight: number;
      }
    >;
    note: string;
  };
}

export interface AlertItem {
  severity: 'info' | 'warning' | 'critical' | string;
  title: string;
  detail: string;
}

export interface OverviewPayload {
  scenario: ScenarioInfo;
  cutoff_step: number;
  cutoff_minute: number;
  weather: WeatherSummary;
  reconstruction: BlackoutPayload['summary'];
  forecast: ForecastPayload['summary'];
  sensor: {
    overall: SensorHealth['overall'];
    sources: SensorSourceHealth[];
    weather: SensorHealth['weather'];
  };
  resources: ResourceInfo[];
  resource_summary: {
    unit_count: number;
    total_capacity_cells: number;
    available_units: number;
  };
  alerts: AlertItem[];
  model: ForecastPayload['model'];
}

export interface UnitTarget {
  cell_id: string;
  x: number;
  y: number;
}

export interface UnitState {
  unit_id: string;
  status: string;
  cell_index: number;
  cell_id: string;
  x: number;
  y: number;
  start_cell: string;
  speed_m_per_min: number;
  capacity_cells: number;
  remaining_capacity: number;
  cooldown_min: number;
  cooldown_steps_left: number;
  target: UnitTarget | null;
  route: string[];
  travel_distance_m: number;
  treated_cells: number;
  explanation: string;
}

export interface StepRecord {
  step: number;
  active_cells: number;
  burned_cells: number;
  affected_cells: number;
  newly_affected: number;
  suppressed_cells: number;
  wind_speed_ms: number;
  wind_from_deg: number;
  temp_c: number;
  humidity_fraction: number;
}

export interface TraceStep {
  step: number;
  active: number[];
  burned: number[];
  suppression: number[];
  metrics: StepRecord;
  units: UnitState[];
}

export interface WindShiftConfig {
  at_offset: number;
  wind_from_deg: number;
  wind_speed_ms: number;
}

export interface SimulationConfig {
  scenario_id: ScenarioId;
  cutoff_step: number;
  strategy: Strategy;
  seed: number;
  horizon_steps: number;
  initial_mode: InitialMode;
  weather_source: WeatherSource;
  wind_shift: WindShiftConfig | null;
  blackout_sources: string[];
  blackout_window: [number, number] | null;
  record_trace: boolean;
}

export interface SimulationResult {
  scenario_id: string;
  cutoff_step: number;
  strategy: string;
  seed: number;
  horizon_steps: number;
  initial_mode: string;
  weather_source: string;
  wind_shift: WindShiftConfig | null;
  initial_active: number;
  initial_affected: number;
  initial_burnable_unburned: number;
  final_active: number;
  final_affected: number;
  newly_affected: number;
  peak_active: number;
  containment_step: number | null;
  containment_minutes: number | null;
  protected_burnable_cells: number;
  newly_affected_burnable_cells: number;
  resource_consumption_cells: number;
  treated_unique_cells: number;
  protected_treated_cells: number;
  travel_distance_m: number;
  coordination_efficiency: number;
  utilization_fraction: number;
  constraint_violations: number;
  reassignments: number;
  elapsed_seconds: number;
  steps: StepRecord[];
  units: UnitState[];
}

export interface SimulationJob {
  job_id: string;
  config: SimulationConfig;
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
  progress: number;
  error: string | null;
  from_cache: boolean;
  result?: SimulationResult;
  trace_available?: boolean;
}

export interface BenchmarkMetric {
  mean: number | null;
  std: number | null;
  min: number | null;
  max: number | null;
  n?: number;
}

export interface BenchmarkReport {
  generated_at_utc: string;
  tag: string;
  scenario_id: string;
  cutoff_step: number;
  horizon_steps: number;
  horizon_minutes: number;
  seeds: number[];
  common_random_numbers: boolean;
  initial_mode: string;
  wind_shift: WindShiftConfig | null;
  by_strategy: Record<
    string,
    { runs: number; metrics: Record<string, BenchmarkMetric> }
  >;
  comparisons_vs_no_intervention: Record<
    string,
    {
      burned_area_change_pct: number;
      burned_area_reduction_pct: number;
      protected_area_gain_cells: number;
      paired_final_affected_difference: { seed: number; none: number; strategy: number }[];
    }
  >;
  total_elapsed_seconds: number;
  notes: string[];
  units: ResourceInfo[];
}

export interface ReplayRun {
  strategy: string;
  summary: Omit<SimulationResult, 'steps' | 'units'>;
  final_units: UnitState[];
  steps: StepRecord[];
  weather: { wind_speed_ms: number; wind_from_deg: number; temp_c: number; humidity_fraction: number }[];
  trace: TraceStep[];
}

export interface ReplayPayload {
  cutoff_step: number;
  seed: number;
  horizon_steps: number;
  wind_shift: WindShiftConfig | null;
  common_random_numbers: boolean;
  runs: ReplayRun[];
}

export interface VerificationCheck {
  id: string;
  name: string;
  status: 'pass' | 'fail' | 'blocked' | string;
  passed: boolean;
  required: boolean;
  detail: string;
  evidence: unknown;
}

export interface VerificationReport {
  generated_at_utc: string;
  status: string;
  failed_required_checks: string[];
  checks: VerificationCheck[];
  blockers: string[];
  submission_schema_status: string;
}

export interface EvaluationCenterPayload {
  verification: VerificationReport;
  model_validation: {
    protocol: Record<string, unknown>;
    before_after_checkpoint_66: Record<string, unknown>;
    targets: Record<
      string,
      {
        selected_predictor: string;
        selected_threshold: number;
        selection_rule: string;
        development: Record<string, Record<string, unknown>>;
        inspected_checkpoint_66: Record<string, unknown>;
      }
    >;
    physics_fusion?: {
      fusion_weights?: Record<string, number>;
      holdout?: Record<string, { fused_selected?: Record<string, unknown> }>;
    };
  };
  model_metadata: Record<string, unknown>;
  benchmarks: Record<string, BenchmarkReport>;
  blind_export: { exists: boolean; bytes: number; sidecar_exists: boolean };
  submission: Record<string, unknown> | null;
  adaption: AdaptionStatus;
}

export interface AdaptionStatus {
  status: string;
  authentication: string;
  api_key_configured: boolean;
  sdk_installed: boolean;
  sdk_version: string | null;
  connection_checked_at_utc: string | null;
  available_credits: number | null;
  generated_experiments: number;
  capabilities: Record<string, string>;
  sanitized_error: { type?: string; http_status?: number | null; message?: string } | null;
  recorded_experiments: number;
  completed_experiments: number;
  runs: Record<string, unknown>[];
  reason: string | null;
  document: string;
  offline_core_unaffected: boolean;
}

export interface ReportItem {
  filename: string;
  title: string;
  bytes: number;
}

export interface SubmissionInfo {
  schema: Record<string, unknown>;
  manifest: Record<string, unknown> | null;
  package_ready: boolean;
  blind_export: { path: string; exists: boolean; bytes: number; download_url: string };
  package_download_url: string;
}
