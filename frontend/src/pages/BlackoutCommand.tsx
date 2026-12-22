import { useMemo, useState } from 'react';
import { AlertTriangle, Clock3, EyeOff, RadioTower, WifiOff } from 'lucide-react';
import { GridCanvas, type GridLayer } from '../components/GridCanvas';
import { CellInspector, Legend, type InspectorRow } from '../components/CellInspector';
import { WindCompass } from '../components/WindCompass';
import { Badge, Button, Card, ErrorState, InfoNote, LoadingState, PageHeader, Stat } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api } from '../lib/api';
import { fmtNumber, fmtProbability } from '../lib/format';
import { useAppStore } from '../store/useAppStore';

type BlackoutLayerId = 'affected' | 'active' | 'thermal' | 'coverage' | 'reliability' | 'conflict' | 'uncertainty';

const BLACKOUT_LAYERS: { id: BlackoutLayerId; label: string }[] = [
  { id: 'affected', label: 'Reconstructed affected' },
  { id: 'active', label: 'Reconstructed active' },
  { id: 'thermal', label: 'Raw thermal evidence' },
  { id: 'coverage', label: 'Coverage & reliability' },
  { id: 'reliability', label: 'Source reliability' },
  { id: 'conflict', label: 'Conflicting readings' },
  { id: 'uncertainty', label: 'Uncertainty' },
];

export function BlackoutCommand() {
  const scenarioId = useAppStore((state) => state.scenarioId);
  const cutoffStep = useAppStore((state) => state.cutoffStep);
  const setScenario = useAppStore((state) => state.setScenario);
  const [layerId, setLayerId] = useState<BlackoutLayerId>('affected');
  const [selected, setSelected] = useState<number | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);

  const terrain = useApi(() => api.terrain(), []);
  const blackout = useApi(() => api.blackout(scenarioId, cutoffStep), [scenarioId, cutoffStep]);
  const forecast = useApi(() => api.forecast(scenarioId, cutoffStep), [scenarioId, cutoffStep]);
  const blindOne = useApi(() => api.forecast('BLIND01', cutoffStep), [cutoffStep]);
  const blindTwo = useApi(() => api.forecast('BLIND02', cutoffStep), [cutoffStep]);

  const layer = useMemo<GridLayer>(() => {
    if (!blackout.data) return { kind: 'terrain' };
    const c = blackout.data.cells;
    switch (layerId) {
      case 'thermal':
        return { kind: 'thermal', thermal: c.thermal_current, coverage: c.sensor_coverage };
      case 'coverage':
        return { kind: 'coverage', coverage: c.sensor_coverage, reliability: c.sensor_reliability, conflict: c.sensor_conflict };
      case 'reliability':
        return { kind: 'probability', values: c.sensor_reliability, ramp: 'reliability', showBlackout: c.blackout_mask, visibleThreshold: 0.005 };
      case 'conflict':
        return { kind: 'probability', values: c.conflict_mask, ramp: 'risk', showBlackout: c.blackout_mask, visibleThreshold: 0.5 };
      case 'uncertainty':
        return { kind: 'probability', values: c.uncertainty, ramp: 'uncertainty', showBlackout: c.blackout_mask, visibleThreshold: 0 };
      case 'active':
        return { kind: 'probability', values: c.active_probability, ramp: 'ember', showBlackout: c.blackout_mask, visibleThreshold: 0.012 };
      default:
        return { kind: 'probability', values: c.affected_probability, ramp: 'ember', showBlackout: c.blackout_mask, visibleThreshold: 0.012 };
    }
  }, [blackout.data, layerId]);

  const rows = useMemo<InspectorRow[]>(() => {
    if (selected === null || !blackout.data) return [];
    const index = selected;
    const c = blackout.data.cells;
    const f = forecast.data?.cells;
    return [
      { label: 'Sensor coverage', value: c.sensor_coverage[index] > 0 ? 'Observed' : 'Blackout', tone: c.sensor_coverage[index] > 0 ? 'cyan' : 'danger' },
      { label: 'Thermal evidence (raw)', value: fmtProbability(c.thermal_current[index], 3) },
      { label: 'Thermal peak', value: fmtProbability(c.thermal_peak[index], 3) },
      { label: 'Sources reporting', value: String(c.source_count[index]) },
      { label: 'Source reliability', value: fmtProbability(c.sensor_reliability[index], 2) },
      { label: 'Source conflict', value: fmtProbability(c.sensor_conflict[index], 2), tone: c.sensor_conflict[index] > 0.5 ? 'amber' : 'default' },
      { label: 'Observation age', value: `${fmtNumber(c.observation_age_steps[index], 1)} steps` },
      { label: 'Observation confidence', value: fmtProbability(c.observation_confidence[index], 2) },
      { label: 'Reconstructed active', value: fmtProbability(c.active_probability[index]), tone: 'ember' },
      { label: 'Reconstructed affected', value: fmtProbability(c.affected_probability[index]), tone: 'amber' },
      { label: 'State confidence', value: fmtProbability(c.state_confidence[index], 2) },
      { label: 'Uncertainty', value: fmtProbability(c.uncertainty[index], 2) },
      { label: 'Forecast new 30 min', value: f ? fmtProbability(f.probability_new_affected_30m[index]) : '—', tone: 'amber' },
      { label: 'Forecast new 60 min', value: f ? fmtProbability(f.probability_new_affected_60m[index]) : '—', tone: 'amber' },
    ];
  }, [blackout.data, forecast.data, selected]);

  if (blackout.loading && !blackout.data) return <LoadingState label="Reconstructing hidden fire state…" />;
  if (blackout.error && !blackout.data) {
    return <ErrorState message={blackout.error} onRetry={blackout.reload} offline={blackout.offline} />;
  }
  const data = blackout.data;
  if (!data) return null;
  const summary = data.summary;
  const health = data.sensor_health;
  const selectedCell = selected ?? hovered;
  const windKnown = data.weather.wind_from_deg !== null && Number.isFinite(data.weather.wind_from_deg);

  return (
    <div className="space-y-4">
      <PageHeader
        title="THE BLACKOUT Command Center"
        description="Resilient state reconstruction under partial observability: coverage gaps, conflicts, delays, source reliability, and the reconstructed fire state."
        tag={<Badge tone="violet">{scenarioId} · step {cutoffStep}</Badge>}
        actions={
          <Button variant="tactical" size="sm" onClick={() => setScenario(scenarioId === 'BLIND01' ? 'BLIND02' : 'BLIND01')}>
            <RadioTower className="h-3.5 w-3.5" />
            {scenarioId === 'BLIND01' ? 'Switch to BLIND02' : 'Switch to BLIND01'}
          </Button>
        }
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat
          label="Blackout zones"
          value={fmtNumber(summary.blackout_cells)}
          hint={`${(summary.blackout_fraction * 100).toFixed(1)}% of cells have no observation by this step`}
          tone="danger"
          icon={<WifiOff className="h-4 w-4" />}
        />
        <Stat
          label="Conflicting cells"
          value={fmtNumber(summary.conflict_cells)}
          hint="Source spread above 0.5 thermal units"
          tone="amber"
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <Stat
          label="Delayed packets"
          value={fmtNumber(health.overall.delayed_packets)}
          hint={`${fmtNumber(health.overall.out_of_order_packets)} out-of-order arrivals · max delay ${health.overall.max_delay_steps} steps`}
          tone="cyan"
          icon={<Clock3 className="h-4 w-4" />}
        />
        <Stat
          label="Observed cells"
          value={fmtNumber(summary.observed_cells)}
          hint={`${fmtNumber(summary.stale_cells)} cells have stale observations`}
          icon={<RadioTower className="h-4 w-4" />}
        />
        <Stat
          label="Mean state uncertainty"
          value={summary.mean_uncertainty.toFixed(2)}
          hint={`Mean source reliability ${summary.mean_sensor_reliability.toFixed(2)}`}
          tone="amber"
          icon={<EyeOff className="h-4 w-4" />}
        />
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Card
          className="xl:col-span-8"
          title="Hidden-state reconstruction map"
          subtitle="Select a layer to compare raw observations with the reconstructed state"
          icon={<RadioTower className="h-4 w-4" />}
          action={
            <div className="flex max-w-[520px] flex-wrap gap-1" role="tablist" aria-label="Blackout layer">
              {BLACKOUT_LAYERS.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  aria-selected={layerId === item.id}
                  onClick={() => setLayerId(item.id)}
                  className={`rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                    layerId === item.id
                      ? 'bg-tactical/15 text-tactical-soft ring-1 ring-inset ring-tactical/40'
                      : 'text-slate-400 hover:bg-ink-750 hover:text-slate-200'
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>
          }
        >
          <div className="grid gap-4 p-4 lg:grid-cols-[minmax(0,1fr)_280px]">
            <div className="space-y-3">
              <GridCanvas
                layer={layer}
                terrain={terrain.data}
                selectedIndex={selected}
                onSelect={setSelected}
                onHover={setHovered}
                label={`BLACKOUT reconstruction map: ${BLACKOUT_LAYERS.find((item) => item.id === layerId)?.label}`}
              />
              <Legend
                title="Legend"
                items={
                  layerId === 'coverage'
                    ? [
                        { color: '#2f9e6e', label: 'Observed · reliable' },
                        { color: '#ffb020', label: 'Conflicting' },
                        { color: '#4b5563', label: 'No observation', pattern: 'hatch' },
                      ]
                    : layerId === 'thermal'
                      ? [
                          { color: '#ffb020', label: 'Raw thermal evidence' },
                          { color: '#4b5563', label: 'No observation', pattern: 'hatch' },
                        ]
                      : [
                          { color: '#ffb020', label: 'Low value' },
                          { color: '#ff6b2c', label: 'High value' },
                          { color: '#4b5563', label: 'No observation', pattern: 'hatch' },
                        ]
                }
              />
              <InfoNote tone="info">
                Only packets with available_step ≤ {cutoffStep} and event_step ≤ {cutoffStep} enter this reconstruction. Sensor confidence hints are never trusted on their own: reliability combines age, agreement, source diversity, and physical plausibility.
              </InfoNote>
            </div>

            <div className="space-y-3">
              {selectedCell !== null && data && (
                <div className="grid grid-cols-2 gap-2">
                  <div className="rounded-lg border border-ink-700 bg-ink-800/50 p-2.5">
                    <div className="kpi-label mb-1.5">Raw observation</div>
                    <div className="mono text-sm text-slate-200">
                      thermal {fmtProbability(data.cells.thermal_current[selectedCell], 3)}
                    </div>
                    <div className="mt-1 text-[11px] text-slate-500">
                      {data.cells.sensor_coverage[selectedCell] > 0
                        ? `${data.cells.source_count[selectedCell]} source(s), age ${data.cells.observation_age_steps[selectedCell].toFixed(1)} steps, reliability ${data.cells.sensor_reliability[selectedCell].toFixed(2)}`
                        : 'No thermal packet available for this cell.'}
                    </div>
                  </div>
                  <div className="rounded-lg border border-tactical/30 bg-tactical/5 p-2.5">
                    <div className="kpi-label mb-1.5">Reconstructed estimate</div>
                    <div className="mono text-sm text-tactical-soft">
                      active {fmtProbability(data.cells.active_probability[selectedCell], 3)}
                    </div>
                    <div className="mono text-sm text-amberrisk-soft">
                      affected {fmtProbability(data.cells.affected_probability[selectedCell], 3)}
                    </div>
                    <div className="mt-1 text-[11px] text-slate-500">
                      uncertainty {data.cells.uncertainty[selectedCell].toFixed(2)} · state confidence {data.cells.state_confidence[selectedCell].toFixed(2)}
                    </div>
                  </div>
                </div>
              )}
              <div className="rounded-lg border border-ink-700 bg-ink-850/60 p-4">
                <CellInspector
                  index={selectedCell}
                  rows={rows}
                  emptyHint="Click a cell to compare the raw sensor evidence with the reconstructed probability and forecast."
                />
              </div>
            </div>
          </div>
        </Card>

        <div className="space-y-4 xl:col-span-4">
          <Card title="Weather observations" icon={<Clock3 className="h-4 w-4" />}>
            <div className="space-y-3 p-4">
              <WindCompass
                direction={windKnown ? (data.weather.wind_from_deg as number) : null}
                speed={Number.isFinite(data.weather.wind_speed_ms) ? data.weather.wind_speed_ms : null}
              />
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="rounded-md bg-ink-800/60 px-2.5 py-1.5">
                  <span className="text-slate-500">Packets </span>
                  <span className="mono text-slate-200">{health.weather.available_packets}</span>
                </div>
                <div className="rounded-md bg-ink-800/60 px-2.5 py-1.5">
                  <span className="text-slate-500">Stations </span>
                  <span className="mono text-slate-200">{health.weather.stations_reporting}</span>
                </div>
                <div className="rounded-md bg-ink-800/60 px-2.5 py-1.5">
                  <span className="text-slate-500">Delayed </span>
                  <span className="mono text-slate-200">{health.weather.delayed_packets}</span>
                </div>
                <div className="rounded-md bg-ink-800/60 px-2.5 py-1.5">
                  <span className="text-slate-500">Max delay </span>
                  <span className="mono text-slate-200">{health.weather.max_delay_steps} steps</span>
                </div>
              </div>
              <div className="text-[11px] leading-relaxed text-slate-500">
                Missing weather components among available packets:{' '}
                {Object.entries(health.weather.missing_components).map(([key, value]) => `${key} ${value}`).join(', ') || 'none'}.
              </div>
            </div>
          </Card>

          <Card title="Sensor reliability" subtitle="Derived from quality hint, age, agreement, and source diversity" icon={<RadioTower className="h-4 w-4" />}>
            <div className="space-y-3 p-4">
              {health.sources.map((source) => (
                <div key={source.source_id} className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="mono font-medium text-slate-200">{source.source_id}</span>
                    <span className="mono text-tactical-soft">{source.mean_reliability.toFixed(3)}</span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-ink-700">
                    <div className="h-full rounded-full bg-gradient-to-r from-forest to-tactical" style={{ width: `${Math.max(2, source.mean_reliability * 100)}%` }} />
                  </div>
                  <div className="grid grid-cols-2 gap-x-3 text-[10px] text-slate-500">
                    <span>{fmtNumber(source.packets_available)} packets · {fmtNumber(source.cells_covered)} cells</span>
                    <span className="text-right">hint {source.mean_quality_hint.toFixed(2)} · agree {source.mean_agreement.toFixed(2)}</span>
                    <span>delay {source.mean_delay_steps.toFixed(1)} steps avg</span>
                    <span className="text-right">age {source.mean_age_steps.toFixed(1)} steps</span>
                  </div>
                </div>
              ))}
              {health.sources.length === 0 && <div className="text-xs text-slate-500">No thermal packets are available at this checkpoint.</div>}
            </div>
          </Card>
        </div>
      </div>

      <Card
        title="Blind scenario forecasts"
        subtitle="Four probability targets for BLIND01 and BLIND02 at the selected checkpoint"
        icon={<RadioTower className="h-4 w-4" />}
      >
        <div className="grid gap-4 p-4 lg:grid-cols-2">
          {[
            { id: 'BLIND01' as const, state: blindOne },
            { id: 'BLIND02' as const, state: blindTwo },
          ].map(({ id, state }) => (
            <div key={id} className="rounded-lg border border-ink-700 bg-ink-800/40 p-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="mono text-sm font-semibold text-slate-100">{id}</span>
                  <Badge tone="amber">blind</Badge>
                </div>
                <Button size="sm" variant="ghost" onClick={() => setScenario(id)}>
                  Open scenario
                </Button>
              </div>
              {state.loading && !state.data ? (
                <div className="mt-3 text-xs text-slate-500">Computing blind forecast…</div>
              ) : state.error && !state.data ? (
                <div className="mt-3 text-xs text-red-300">{state.error}</div>
              ) : state.data ? (
                <>
                  <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded-md bg-ink-850 px-2.5 py-2">
                      <div className="kpi-label">Mean affected</div>
                      <div className="mono mt-0.5 text-slate-200">{(state.data.summary.mean_cumulative_affected * 100).toFixed(1)}%</div>
                    </div>
                    <div className="rounded-md bg-ink-850 px-2.5 py-2">
                      <div className="kpi-label">Mean new 30m</div>
                      <div className="mono mt-0.5 text-amberrisk-soft">{(state.data.summary.mean_new_affected_30m * 100).toFixed(2)}%</div>
                    </div>
                    <div className="rounded-md bg-ink-850 px-2.5 py-2">
                      <div className="kpi-label">Mean new 60m</div>
                      <div className="mono mt-0.5 text-amberrisk-soft">{(state.data.summary.mean_new_affected_60m * 100).toFixed(2)}%</div>
                    </div>
                    <div className="rounded-md bg-ink-850 px-2.5 py-2">
                      <div className="kpi-label">Cells &gt; 20% risk</div>
                      <div className="mono mt-0.5 text-slate-200">{state.data.summary.cells_new_60m_above_20pct}</div>
                    </div>
                  </div>
                  <div className="mt-3 space-y-1">
                    {state.data.summary.top_risk_cells.slice(0, 3).map((cell) => (
                      <div key={cell.cell_id} className="flex justify-between text-[11px] text-slate-400">
                        <span className="mono text-tactical-soft">{cell.cell_id}</span>
                        <span className="mono">new60 {fmtProbability(cell.probability_new_affected_60m)}</span>
                      </div>
                    ))}
                  </div>
                </>
              ) : null}
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
