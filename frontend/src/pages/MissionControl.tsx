import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  Clock,
  Flame,
  Info,
  RadioTower,
  Shield,
  Siren,
  TrendingUp,
  Users,
} from 'lucide-react';
import { GridCanvas, type GridLayer } from '../components/GridCanvas';
import { CellInspector, Legend, type InspectorRow } from '../components/CellInspector';
import { WindCompass } from '../components/WindCompass';
import { Badge, Button, Card, ErrorState, InfoNote, LoadingState, PageHeader, Stat } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api } from '../lib/api';
import { cellCoords, cellIdFromIndex, fmtMinutes, fmtNumber, fmtPercent, fmtProbability } from '../lib/format';
import { LAND_COVER_NAMES } from '../lib/palette';
import { useAppStore } from '../store/useAppStore';

type MapMode = 'affected' | 'active' | 'forecast' | 'coverage';

const MAP_MODES: { id: MapMode; label: string }[] = [
  { id: 'affected', label: 'Reconstructed affected' },
  { id: 'active', label: 'Active burning' },
  { id: 'forecast', label: '60-min spread risk' },
  { id: 'coverage', label: 'Sensor coverage' },
];

export function MissionControl() {
  const scenarioId = useAppStore((state) => state.scenarioId);
  const cutoffStep = useAppStore((state) => state.cutoffStep);
  const [mapMode, setMapMode] = useState<MapMode>('affected');
  const [selected, setSelected] = useState<number | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);

  const terrain = useApi(() => api.terrain(), []);
  const overview = useApi(() => api.overview(scenarioId, cutoffStep), [scenarioId, cutoffStep]);
  const blackout = useApi(() => api.blackout(scenarioId, cutoffStep), [scenarioId, cutoffStep]);
  const forecast = useApi(() => api.forecast(scenarioId, cutoffStep), [scenarioId, cutoffStep]);

  const layer = useMemo<GridLayer>(() => {
    if (mapMode === 'coverage' && blackout.data) {
      return {
        kind: 'coverage',
        coverage: blackout.data.cells.sensor_coverage,
        reliability: blackout.data.cells.sensor_reliability,
        conflict: blackout.data.cells.sensor_conflict,
      };
    }
    if (mapMode === 'forecast' && forecast.data) {
      return {
        kind: 'probability',
        values: forecast.data.cells.probability_new_affected_60m,
        ramp: 'risk',
        showBlackout: blackout.data?.cells.blackout_mask,
        visibleThreshold: 0.015,
      };
    }
    if (blackout.data) {
      return {
        kind: 'probability',
        values:
          mapMode === 'active'
            ? blackout.data.cells.active_probability
            : blackout.data.cells.affected_probability,
        ramp: 'ember',
        showBlackout: blackout.data.cells.blackout_mask,
        visibleThreshold: 0.015,
      };
    }
    return { kind: 'terrain' };
  }, [blackout.data, forecast.data, mapMode]);

  const inspectorRows = useMemo<InspectorRow[]>(() => {
    if (selected === null || !terrain.data || !blackout.data) return [];
    const index = selected;
    const b = blackout.data.cells;
    const f = forecast.data?.cells;
    return [
      { label: 'Land cover', value: LAND_COVER_NAMES[terrain.data.land_cover[index]] ?? 'Unknown' },
      { label: 'Elevation', value: `${fmtNumber(terrain.data.elevation_m[index], 0)} m` },
      { label: 'Slope', value: `${fmtNumber(terrain.data.slope_deg[index], 1)}°` },
      { label: 'Fuel density', value: fmtProbability(terrain.data.fuel_density[index], 2) },
      { label: 'Fuel moisture', value: fmtProbability(terrain.data.fuel_moisture[index], 2) },
      {
        label: 'Active burning p',
        value: fmtProbability(b.active_probability[index]),
        tone: 'ember',
      },
      {
        label: 'Cumulative affected p',
        value: fmtProbability(b.affected_probability[index]),
        tone: 'amber',
      },
      {
        label: 'New spread 30 min',
        value: f ? fmtProbability(f.probability_new_affected_30m[index]) : '—',
        tone: 'amber',
      },
      {
        label: 'New spread 60 min',
        value: f ? fmtProbability(f.probability_new_affected_60m[index]) : '—',
        tone: 'amber',
      },
      {
        label: 'Sensor coverage',
        value: b.sensor_coverage[index] > 0 ? 'Observed' : 'No observation',
        tone: b.sensor_coverage[index] > 0 ? 'cyan' : 'default',
      },
      {
        label: 'Observation reliability',
        value: fmtProbability(b.sensor_reliability[index], 2),
      },
      {
        label: 'Uncertainty',
        value: fmtProbability(b.uncertainty[index], 2),
      },
    ];
  }, [blackout.data, forecast.data, selected, terrain.data]);

  if (overview.loading && !overview.data) return <LoadingState label="Loading mission state…" />;
  if (overview.error && !overview.data) {
    return <ErrorState message={overview.error} onRetry={overview.reload} offline={overview.offline} />;
  }
  const data = overview.data;
  if (!data) return null;
  const weather = data.weather;
  const windKnown = weather.wind_from_deg !== null && Number.isFinite(weather.wind_from_deg);

  return (
    <div className="space-y-4">
      <PageHeader
        title="Mission Control"
        description="Operational overview of the reconstructed wildfire state, observation network, forecast risk, and available containment resources."
        tag={
          <Badge tone={data.scenario.has_truth ? 'forest' : 'amber'}>
            {data.scenario.scenario_id} · {data.scenario.has_truth ? 'calibration' : 'blind'} · step {cutoffStep}
          </Badge>
        }
        actions={
          <>
            <Link to="/containment">
              <Button variant="primary" size="sm">
                <Shield className="h-3.5 w-3.5" /> Open containment ops
              </Button>
            </Link>
            <Link to="/blackout">
              <Button variant="tactical" size="sm">
                <RadioTower className="h-3.5 w-3.5" /> BLACKOUT command
              </Button>
            </Link>
          </>
        }
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat
          label="Simulation time"
          value={`${fmtMinutes(cutoffStep)}`}
          hint={`Step ${cutoffStep} of ${data.scenario.last_truth_step} · ${cutoffStep * 10} min elapsed`}
          icon={<Clock className="h-4 w-4" />}
        />
        <Stat
          label="Active burning"
          value={fmtNumber(data.reconstruction.active_cells_above_half)}
          hint={`${data.reconstruction.active_mass.toFixed(0)} expected active cells from reconstruction`}
          tone="ember"
          icon={<Flame className="h-4 w-4" />}
        />
        <Stat
          label="Cumulative affected"
          value={fmtNumber(data.reconstruction.affected_cells_above_half)}
          hint={`${data.reconstruction.affected_mass.toFixed(0)} expected affected cells of 4,096`}
          tone="amber"
          icon={<TrendingUp className="h-4 w-4" />}
        />
        <Stat
          label="Resources available"
          value={`${data.resource_summary.available_units}/${data.resource_summary.unit_count}`}
          hint={`${data.resource_summary.total_capacity_cells} cells total suppression capacity`}
          tone="cyan"
          icon={<Users className="h-4 w-4" />}
        />
        <Stat
          label="60-min risk"
          value={fmtNumber(data.forecast.cells_new_60m_above_20pct)}
          hint={`cells above 20% new-spread probability · mean ${fmtPercent(data.forecast.mean_new_affected_60m, 2)}`}
          tone="amber"
          icon={<Siren className="h-4 w-4" />}
        />
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Card
          className="xl:col-span-8"
          title="Forest map"
          subtitle="64 × 64 grid · 100 m cells · click a cell to inspect"
          icon={<Flame className="h-4 w-4" />}
          action={
            <div className="flex flex-wrap gap-1" role="tablist" aria-label="Map layer">
              {MAP_MODES.map((mode) => (
                <button
                  key={mode.id}
                  type="button"
                  role="tab"
                  aria-selected={mapMode === mode.id}
                  onClick={() => setMapMode(mode.id)}
                  className={`rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                    mapMode === mode.id
                      ? 'bg-ember/15 text-ember-soft ring-1 ring-inset ring-ember/40'
                      : 'text-slate-400 hover:bg-ink-750 hover:text-slate-200'
                  }`}
                >
                  {mode.label}
                </button>
              ))}
            </div>
          }
        >
          <div className="grid gap-4 p-4 lg:grid-cols-[minmax(0,1fr)_260px]">
            <div className="space-y-3">
              {blackout.loading && !blackout.data ? (
                <div className="flex aspect-square items-center justify-center rounded-lg border border-ink-700 text-sm text-slate-500">
                  Loading grid…
                </div>
              ) : (
                <GridCanvas
                  layer={layer}
                  terrain={terrain.data}
                  selectedIndex={selected}
                  onSelect={setSelected}
                  onHover={setHovered}
                  label={`Wildfire map: ${MAP_MODES.find((m) => m.id === mapMode)?.label}`}
                />
              )}
              <Legend
                items={
                  mapMode === 'coverage'
                    ? [
                        { color: '#2f9e6e', label: 'Observed · high reliability' },
                        { color: '#ffb020', label: 'Conflicting sources' },
                        { color: '#4b5563', label: 'No observation (blackout)', pattern: 'hatch' },
                      ]
                    : mapMode === 'forecast'
                      ? [
                          { color: '#ffb020', label: 'Low spread risk' },
                          { color: '#ff6b2c', label: 'High 60-min risk' },
                          { color: '#4b5563', label: 'No observation', pattern: 'hatch' },
                        ]
                      : [
                          { color: '#ff6b2c', label: 'Fire probability (ember ramp)' },
                          { color: '#2f9e6e', label: 'Terrain · burnable' },
                          { color: '#4b5563', label: 'No observation', pattern: 'hatch' },
                        ]
                }
                title="Legend"
              />
              <InfoNote>
                Fire probabilities are reconstructed from packets available by step {cutoffStep} only
                (arrival time gate). {!data.scenario.has_truth && 'This is a blind scenario: no outcome labels exist.'}
              </InfoNote>
            </div>
            <div className="space-y-3">
              <CellInspector
                index={selected ?? hovered}
                rows={inspectorRows}
                footer={
                  forecast.data?.cells.physics_calibrated_new_60m
                    ? 'New-spread probabilities use the calibrated physics ensemble (validated fusion weight).'
                    : 'New-spread probabilities use the validation-selected predictor.'
                }
              />
              <div className="rounded-lg border border-ink-700/70 bg-ink-800/50 p-3">
                <div className="kpi-label mb-2">Top 60-minute risk cells</div>
                <div className="space-y-1">
                  {data.forecast.top_risk_cells.slice(0, 5).map((cell) => (
                    <button
                      key={cell.cell_id}
                      type="button"
                      onClick={() => {
                        setSelected(cell.cell_index);
                        setMapMode('forecast');
                      }}
                      className="flex w-full items-center justify-between rounded-md px-2 py-1.5 text-xs text-slate-300 hover:bg-ink-750"
                    >
                      <span className="mono text-tactical-soft">{cell.cell_id}</span>
                      <span className="mono">{fmtProbability(cell.probability_new_affected_60m)}</span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </Card>

        <div className="space-y-4 xl:col-span-4">
          <Card title="Weather & wind" subtitle="Availability-safe reconstruction at this checkpoint" icon={<Clock className="h-4 w-4" />}>
            <div className="space-y-3 p-4">
              <WindCompass
                direction={windKnown ? (weather.wind_from_deg as number) : null}
                speed={Number.isFinite(weather.wind_speed_ms) ? weather.wind_speed_ms : null}
              />
              <div className="grid grid-cols-3 gap-2 text-xs">
                <div className="rounded-lg bg-ink-800/70 px-2.5 py-2">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500">Temp</div>
                  <div className="mono mt-0.5 text-slate-200">
                    {Number.isFinite(weather.temperature_c) ? `${weather.temperature_c.toFixed(1)} °C` : '—'}
                  </div>
                </div>
                <div className="rounded-lg bg-ink-800/70 px-2.5 py-2">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500">Humidity</div>
                  <div className="mono mt-0.5 text-slate-200">
                    {Number.isFinite(weather.humidity_fraction)
                      ? `${(weather.humidity_fraction * 100).toFixed(0)}%`
                      : '—'}
                  </div>
                </div>
                <div className="rounded-lg bg-ink-800/70 px-2.5 py-2">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500">Obs age</div>
                  <div className="mono mt-0.5 text-slate-200">
                    {Number.isFinite(weather.weather_age_steps) ? `${weather.weather_age_steps.toFixed(1)} steps` : '—'}
                  </div>
                </div>
              </div>
            </div>
          </Card>

          <Card
            title="Sensor network"
            subtitle={`${data.sensor.overall.observed_cells} of 4,096 cells observed`}
            icon={<RadioTower className="h-4 w-4" />}
            action={
              <Link to="/blackout" className="text-xs text-tactical-soft hover:underline">
                Inspect <ArrowRight className="inline h-3 w-3" />
              </Link>
            }
          >
            <div className="space-y-3 p-4">
              <div className="h-2 w-full overflow-hidden rounded-full bg-ink-700">
                <div
                  className="h-full bg-gradient-to-r from-forest to-tactical"
                  style={{ width: `${(data.sensor.overall.observed_cells / 4096) * 100}%` }}
                />
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="flex justify-between rounded-md bg-ink-800/60 px-2.5 py-1.5">
                  <span className="text-slate-500">Coverage</span>
                  <span className="mono text-slate-200">{((data.sensor.overall.observed_cells / 4096) * 100).toFixed(1)}%</span>
                </div>
                <div className="flex justify-between rounded-md bg-ink-800/60 px-2.5 py-1.5">
                  <span className="text-slate-500">Blackout cells</span>
                  <span className="mono text-slate-200">{fmtNumber(data.sensor.overall.blackout_cells)}</span>
                </div>
                <div className="flex justify-between rounded-md bg-ink-800/60 px-2.5 py-1.5">
                  <span className="text-slate-500">Conflicts</span>
                  <span className="mono text-amberrisk-soft">{fmtNumber(data.sensor.overall.conflict_cells)}</span>
                </div>
                <div className="flex justify-between rounded-md bg-ink-800/60 px-2.5 py-1.5">
                  <span className="text-slate-500">Delayed</span>
                  <span className="mono text-slate-200">{fmtNumber(data.sensor.overall.delayed_packets)}</span>
                </div>
              </div>
              <div className="space-y-1.5">
                {data.sensor.sources.map((source) => (
                  <div key={source.source_id} className="flex items-center gap-2 text-xs">
                    <span className="w-20 shrink-0 font-mono text-slate-300">{source.source_id}</span>
                    <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-ink-700">
                      <div
                        className="h-full rounded-full bg-tactical"
                        style={{ width: `${Math.max(2, source.mean_reliability * 100)}%` }}
                      />
                    </div>
                    <span className="mono w-10 text-right text-slate-400">{source.mean_reliability.toFixed(2)}</span>
                  </div>
                ))}
              </div>
            </div>
          </Card>

          <Card
            title="Alerts"
            subtitle={`${data.alerts.length} active notice${data.alerts.length === 1 ? '' : 's'}`}
            icon={<AlertTriangle className="h-4 w-4" />}
          >
            <div className="space-y-2 p-4">
              {data.alerts.length === 0 && (
                <div className="text-xs text-slate-500">No alerts at this checkpoint.</div>
              )}
              {data.alerts.map((alert) => (
                <div
                  key={alert.title}
                  className={`rounded-lg border px-3 py-2 text-xs leading-relaxed ${
                    alert.severity === 'critical'
                      ? 'border-red-800/60 bg-red-950/30 text-red-200'
                      : alert.severity === 'warning'
                        ? 'border-amberrisk/30 bg-amberrisk/5 text-amberrisk-soft'
                        : 'border-ink-600 bg-ink-800/50 text-slate-400'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-semibold">
                    {alert.severity === 'info' ? <Info className="h-3.5 w-3.5" /> : <AlertTriangle className="h-3.5 w-3.5" />}
                    {alert.title}
                  </div>
                  <div className="mt-1 opacity-90">{alert.detail}</div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      </div>

      <Card title="Forecast risk summary" icon={<TrendingUp className="h-4 w-4" />}>
        <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-lg bg-ink-800/60 p-3">
            <div className="kpi-label">Mean 30-minute new spread</div>
            <div className="mono mt-1 text-xl text-amberrisk-soft">{fmtPercent(data.forecast.mean_new_affected_30m, 2)}</div>
          </div>
          <div className="rounded-lg bg-ink-800/60 p-3">
            <div className="kpi-label">Mean 60-minute new spread</div>
            <div className="mono mt-1 text-xl text-amberrisk-soft">{fmtPercent(data.forecast.mean_new_affected_60m, 2)}</div>
          </div>
          <div className="rounded-lg bg-ink-800/60 p-3">
            <div className="kpi-label">Cells above 10% / 20% risk</div>
            <div className="mono mt-1 text-xl text-slate-100">
              {fmtNumber(data.forecast.cells_new_60m_above_10pct)} / {fmtNumber(data.forecast.cells_new_60m_above_20pct)}
            </div>
          </div>
          <div className="rounded-lg bg-ink-800/60 p-3">
            <div className="kpi-label">Mean state uncertainty</div>
            <div className="mono mt-1 text-xl text-slate-100">{data.reconstruction.mean_uncertainty.toFixed(2)}</div>
          </div>
        </div>
        <div className="border-t border-ink-700/70 px-4 py-3 text-[11px] leading-relaxed text-slate-500">
          Predictors: {Object.entries(data.model.selected_predictors).map(([target, predictor]) => `${target} → ${predictor}`).join(' · ')}.
          Fusion weights {JSON.stringify(data.model.fusion_weights)}. {data.model.note}
        </div>
      </Card>

      <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
        <span>Inspected cell: {selected !== null ? cellIdFromIndex(selected) : 'none'}</span>
        {hovered !== null && selected !== null && (
          <span>· hovered {cellIdFromIndex(hovered)} at {cellCoords(hovered).x_m} m E / {cellCoords(hovered).y_m} m N</span>
        )}
      </div>
    </div>
  );
}
