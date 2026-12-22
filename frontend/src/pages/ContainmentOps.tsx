import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, FlaskConical, Play, Shield, Square, Users } from 'lucide-react';
import { PlaybackBar } from '../components/PlaybackBar';
import { SimulationReplay } from '../components/SimulationReplay';
import {
  Badge,
  Button,
  Card,
  ErrorState,
  InfoNote,
  LoadingState,
  PageHeader,
  ProgressBar,
  Select,
  Stat,
} from '../components/ui';
import { useApi } from '../hooks/useApi';
import { usePlayback, useSimulationRunner } from '../hooks/useSimulationRunner';
import { api } from '../lib/api';
import { fmtDistance, fmtMinutes, fmtNumber, fmtPercent, strategyLabel } from '../lib/format';
import type { InitialMode, SimulationConfig, Strategy, WeatherSource } from '../lib/types';
import { useAppStore } from '../store/useAppStore';

export function ContainmentOps() {
  const scenarioId = useAppStore((state) => state.scenarioId);
  const cutoffStep = useAppStore((state) => state.cutoffStep);
  const resources = useAppStore((state) => state.resources);
  const [strategy, setStrategy] = useState<Strategy>('optimized');
  const [seed, setSeed] = useState(2026);
  const [horizon, setHorizon] = useState(30);
  const [initialMode, setInitialMode] = useState<InitialMode>(scenarioId === 'CAL01' ? 'truth' : 'reconstruction');
  const [weatherSource, setWeatherSource] = useState<WeatherSource>('reference');
  const [windShiftEnabled, setWindShiftEnabled] = useState(false);
  const [selectedUnitId, setSelectedUnitId] = useState<string | null>(null);

  const terrain = useApi(() => api.terrain(), []);
  const overview = useApi(() => api.overview(scenarioId, cutoffStep), [scenarioId, cutoffStep]);
  const runner = useSimulationRunner();
  const trace = runner.trace;
  const playback = usePlayback(trace?.length ?? 0);

  const effectiveInitialMode: InitialMode = scenarioId === 'CAL01' ? initialMode : 'reconstruction';

  const runSimulation = () => {
    const config: SimulationConfig = {
      scenario_id: scenarioId,
      cutoff_step: cutoffStep,
      strategy,
      seed: Math.max(0, Math.floor(seed)),
      horizon_steps: horizon,
      initial_mode: effectiveInitialMode,
      weather_source: weatherSource,
      wind_shift: windShiftEnabled
        ? { at_offset: Math.min(12, horizon - 1), wind_from_deg: 270, wind_speed_ms: 12 }
        : null,
      blackout_sources: [],
      blackout_window: null,
      record_trace: true,
    };
    void runner.run(config);
  };

  const currentStep = trace && trace.length > 0 ? trace[Math.min(playback.index, trace.length - 1)] : null;
  const result = runner.job?.result;
  const currentUnits = useMemo(() => currentStep?.units ?? [], [currentStep]);

  if (overview.loading && !overview.data) return <LoadingState label="Loading containment operations…" />;
  if (overview.error && !overview.data) {
    return <ErrorState message={overview.error} onRetry={overview.reload} offline={overview.offline} />;
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Containment Operations"
        description="Coordinate simulated firefighting units under data-driven constraints: movement speed, suppression capacity, cooldown, and terrain-aware travel."
        tag={<Badge tone="cyan">{strategyLabel(strategy)}</Badge>}
        actions={
          <Link to="/simulation">
            <Button variant="tactical" size="sm">
              <FlaskConical className="h-3.5 w-3.5" /> Open Simulation Lab <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </Link>
        }
      />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Card className="xl:col-span-5" title="Tasking configuration" icon={<Shield className="h-4 w-4" />}>
          <div className="space-y-3 p-4">
            <div className="grid grid-cols-2 gap-3">
              <label className="space-y-1 text-xs text-slate-400">
                <span>Strategy</span>
                <Select value={strategy} onChange={(event) => setStrategy(event.target.value as Strategy)} className="w-full" aria-label="Strategy">
                  <option value="none">No intervention</option>
                  <option value="conventional">Conventional baseline</option>
                  <option value="optimized">AI-optimised adaptive</option>
                </Select>
              </label>
              <label className="space-y-1 text-xs text-slate-400">
                <span>Initial state</span>
                <Select
                  value={effectiveInitialMode}
                  onChange={(event) => setInitialMode(event.target.value as InitialMode)}
                  className="w-full"
                  disabled={scenarioId !== 'CAL01'}
                  aria-label="Initial state"
                >
                  <option value="truth">CAL01 labelled state</option>
                  <option value="reconstruction">Reconstructed from observations</option>
                </Select>
              </label>
              <label className="space-y-1 text-xs text-slate-400">
                <span>Horizon</span>
                <Select value={String(horizon)} onChange={(event) => setHorizon(Number(event.target.value))} className="w-full" aria-label="Horizon">
                  {[6, 12, 18, 24, 30, 36, 48, 60].map((value) => (
                    <option key={value} value={value}>
                      {fmtMinutes(value)} ({value} steps)
                    </option>
                  ))}
                </Select>
              </label>
              <label className="space-y-1 text-xs text-slate-400">
                <span>Weather driver</span>
                <Select value={weatherSource} onChange={(event) => setWeatherSource(event.target.value as WeatherSource)} className="w-full" aria-label="Weather source">
                  <option value="reference">Reference stations</option>
                  <option value="packets">Scenario packets (availability-safe)</option>
                </Select>
              </label>
              <label className="space-y-1 text-xs text-slate-400">
                <span>Random seed</span>
                <input
                  type="number"
                  min={0}
                  value={seed}
                  onChange={(event) => setSeed(Number(event.target.value))}
                  className="mono h-9 w-full rounded-lg border border-ink-600/80 bg-ink-800 px-3 text-sm text-slate-200 outline-none focus:border-tactical"
                  aria-label="Random seed"
                />
              </label>
              <label className="flex items-end gap-2 pb-2 text-xs text-slate-400">
                <input
                  type="checkbox"
                  checked={windShiftEnabled}
                  onChange={(event) => setWindShiftEnabled(event.target.checked)}
                  className="h-3.5 w-3.5 accent-[#ffb020]"
                />
                Wind shift at step {Math.min(12, horizon - 1)} (270° · 12 m/s)
              </label>
            </div>
            <InfoNote>
              {scenarioId === 'CAL01'
                ? 'CAL01 labelled state is authorised for development. Reconstructed mode uses only packets available by the checkpoint.'
                : 'Blind scenario: the initial state is reconstructed from packets available by the checkpoint; no truth labels exist.'}{' '}
              Common random numbers make runs with the same seed comparable.
            </InfoNote>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="primary" onClick={runSimulation} disabled={runner.busy} data-testid="run-simulation">
                <Play className="h-4 w-4" /> {runner.busy ? 'Simulation running…' : 'Run simulation'}
              </Button>
              {runner.job && ['queued', 'running'].includes(runner.job.status) && (
                <Button variant="danger" onClick={() => void runner.cancel()}>
                  <Square className="h-3.5 w-3.5" /> Cancel
                </Button>
              )}
              {runner.job && <Badge tone={runner.job.status === 'completed' ? 'forest' : runner.job.status === 'failed' ? 'danger' : 'amber'}>{runner.job.status}</Badge>}
              {runner.job?.from_cache && <Badge tone="cyan">cached result</Badge>}
            </div>
            {runner.busy && runner.job && (
              <div className="space-y-1">
                <ProgressBar value={runner.job.progress} />
                <div className="mono text-[11px] text-slate-500">Progress {runner.job.progress.toFixed(0)}% · job {runner.job.job_id}</div>
              </div>
            )}
            {runner.error && (
              <div className="rounded-lg border border-red-900/50 bg-red-950/30 px-3 py-2 text-xs text-red-200">{runner.error}</div>
            )}
          </div>
        </Card>

        <Card className="xl:col-span-7" title="Unit roster & operational constraints" subtitle="Loaded from core_reference/resources.csv — never hardcoded" icon={<Users className="h-4 w-4" />}>
          <div className="overflow-x-auto p-4">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-ink-700 text-[10px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-3">Unit</th>
                  <th className="py-2 pr-3">Start cell</th>
                  <th className="py-2 pr-3">Speed</th>
                  <th className="py-2 pr-3">Capacity</th>
                  <th className="py-2 pr-3">Cooldown</th>
                  <th className="py-2">Step budget</th>
                </tr>
              </thead>
              <tbody className="mono">
                {resources.map((unit) => (
                  <tr key={unit.unit_id} className="border-b border-ink-800">
                    <td className="py-2 pr-3 text-tactical-soft">{unit.unit_id}</td>
                    <td className="py-2 pr-3">{unit.start_cell}</td>
                    <td className="py-2 pr-3">{unit.speed_m_per_min} m/min</td>
                    <td className="py-2 pr-3">{unit.capacity_cells} cells</td>
                    <td className="py-2 pr-3">{unit.cooldown_min} min</td>
                    <td className="py-2">{fmtDistance(unit.speed_m_per_min * 10)} / 10 min</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
              A unit moves along an 8-connected terrain-weighted path within its per-step distance budget, treats up to 3 sector cells per step up to its deployment capacity, and must cool down for the supplied duration after capacity is exhausted.
              {overview.data && ` Initial fire at step ${cutoffStep}: ${fmtNumber(overview.data.reconstruction.affected_cells_above_half)} affected cells, ${fmtNumber(overview.data.reconstruction.active_cells_above_half)} active cells (reconstructed).`}
            </p>
          </div>
        </Card>
      </div>

      {runner.job?.status === 'completed' && result && trace && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4 xl:grid-cols-8">
            <Stat label="Final affected" value={fmtNumber(result.final_affected)} hint={`initial ${fmtNumber(result.initial_affected)}`} tone="amber" />
            <Stat label="Newly affected" value={fmtNumber(result.newly_affected)} hint={`${fmtNumber(result.initial_burnable_unburned)} burnable cells were unburned`} />
            <Stat label="Protected burnable" value={fmtNumber(result.protected_burnable_cells)} tone="forest" />
            <Stat label="Peak active" value={fmtNumber(result.peak_active)} tone="ember" />
            <Stat label="Containment time" value={result.containment_step !== null ? `${result.containment_step} steps` : 'Not reached'} hint={fmtMinutes(result.containment_step)} />
            <Stat label="Resource consumed" value={`${fmtNumber(result.resource_consumption_cells)} cells`} tone="cyan" />
            <Stat label="Unit travel" value={fmtDistance(result.travel_distance_m)} tone="cyan" />
            <Stat label="Coordination" value={fmtPercent(result.coordination_efficiency, 0)} hint={`${result.constraint_violations} constraint violations`} />
          </div>

          <Card title="Simulation playback" subtitle={`${strategyLabel(result.strategy)} · seed ${result.seed} · ${result.horizon_steps} steps · ${result.elapsed_seconds.toFixed(2)} s runtime`}>
            <div className="space-y-4 p-4">
              <PlaybackBar
                length={trace.length}
                index={playback.index}
                playing={playback.playing}
                speed={playback.speed}
                onToggle={playback.toggle}
                onIndex={playback.setIndex}
                onSpeed={playback.setSpeed}
                onReset={playback.reset}
                caption={`${result.horizon_steps}-step horizon`}
                checkpointStep={result.cutoff_step}
              />
            </div>
          </Card>

          <SimulationReplay
            terrain={terrain.data}
            traceStep={currentStep}
            units={currentUnits}
            selectedUnitId={selectedUnitId}
            onSelectUnit={setSelectedUnitId}
            initialAffected={result.initial_affected}
            objective={{
              protectedCells: result.protected_burnable_cells,
              initialAffected: result.initial_affected,
              horizonSteps: result.horizon_steps,
            }}
          />
        </>
      )}

      {!runner.job && (
        <Card title="How containment tasking works" icon={<Shield className="h-4 w-4" />}>
          <div className="grid gap-3 p-4 text-xs leading-relaxed text-slate-400 md:grid-cols-3">
            <div className="rounded-lg bg-ink-800/50 p-3">
              <div className="mb-1 font-semibold text-slate-200">1 · Reconstruct or seed state</div>
              Use the CAL01 labelled state for development benchmarks, or reconstruct the state from available packets for blind or blackout experiments.
            </div>
            <div className="rounded-lg bg-ink-800/50 p-3">
              <div className="mb-1 font-semibold text-slate-200">2 · Plan sectors</div>
              The optimised planner scores forecast-risk frontier cells and active spread sources, then solves a bounded minimum-cost assignment with a greedy fallback.
            </div>
            <div className="rounded-lg bg-ink-800/50 p-3">
              <div className="mb-1 font-semibold text-slate-200">3 · Execute under constraints</div>
              Units travel along terrain-weighted routes, suppress at a bounded rate, and enter cooldown after capacity is exhausted. Every transition is checked for violations.
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
