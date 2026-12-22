import { useMemo, useState } from 'react';
import { FlaskConical, Play, RotateCcw, Square, Wind } from 'lucide-react';
import { PlaybackBar } from '../components/PlaybackBar';
import { SimulationReplay } from '../components/SimulationReplay';
import {
  Badge,
  Button,
  Card,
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
import { fmtDistance, fmtMinutes, fmtNumber, strategyLabel } from '../lib/format';
import type { InitialMode, SimulationConfig, Strategy, WeatherSource } from '../lib/types';
import { useAppStore } from '../store/useAppStore';

const SOURCES = ['DRONE_A', 'DRONE_B', 'SAT_A', 'GROUND_A'];

export function SimulationLab() {
  const scenarioId = useAppStore((state) => state.scenarioId);
  const cutoffStep = useAppStore((state) => state.cutoffStep);
  const scenarios = useAppStore((state) => state.scenarios);

  const [strategy, setStrategy] = useState<Strategy>('optimized');
  const [initialMode, setInitialMode] = useState<InitialMode>(scenarioId === 'CAL01' ? 'truth' : 'reconstruction');
  const [weatherSource, setWeatherSource] = useState<WeatherSource>('reference');
  const [seed, setSeed] = useState(2026);
  const [horizon, setHorizon] = useState(30);
  const [windShiftOn, setWindShiftOn] = useState(false);
  const [windOffset, setWindOffset] = useState(12);
  const [windFrom, setWindFrom] = useState(270);
  const [windSpeed, setWindSpeed] = useState(12);
  const [blackoutOn, setBlackoutOn] = useState(false);
  const [blackoutSources, setBlackoutSources] = useState<string[]>([]);
  const [blackoutWindowOn, setBlackoutWindowOn] = useState(false);
  const [blackoutStart, setBlackoutStart] = useState(24);
  const [blackoutEnd, setBlackoutEnd] = useState(40);
  const [selectedUnitId, setSelectedUnitId] = useState<string | null>(null);

  const terrain = useApi(() => api.terrain(), []);
  const runner = useSimulationRunner();
  const trace = runner.trace;
  const playback = usePlayback(trace?.length ?? 0);

  const scenario = scenarios.find((item) => item.scenario_id === scenarioId);
  const effectiveInitialMode: InitialMode =
    blackoutOn || scenarioId !== 'CAL01' ? 'reconstruction' : initialMode;
  const effectiveOffset = Math.min(windOffset, Math.max(0, horizon - 1));

  const toggleSource = (source: string) => {
    setBlackoutSources((current) =>
      current.includes(source) ? current.filter((item) => item !== source) : [...current, source],
    );
    setBlackoutOn(true);
  };

  const runExperiment = () => {
    const config: SimulationConfig = {
      scenario_id: scenarioId,
      cutoff_step: cutoffStep,
      strategy,
      seed: Math.max(0, Math.floor(seed)),
      horizon_steps: horizon,
      initial_mode: effectiveInitialMode,
      weather_source: weatherSource,
      wind_shift: windShiftOn
        ? { at_offset: effectiveOffset, wind_from_deg: windFrom % 360, wind_speed_ms: windSpeed }
        : null,
      blackout_sources: blackoutOn ? blackoutSources : [],
      blackout_window: blackoutOn && blackoutWindowOn ? [blackoutStart, blackoutEnd] : null,
      record_trace: true,
    };
    void runner.run(config);
  };

  const currentStep = trace && trace.length > 0 ? trace[Math.min(playback.index, trace.length - 1)] : null;
  const result = runner.job?.result;
  const currentUnits = useMemo(() => currentStep?.units ?? [], [currentStep]);
  const resetExperiment = () => {
    runner.reset();
    playback.reset();
    setSelectedUnitId(null);
  };

  if (!scenario) {
    return <LoadingState label="Loading scenarios…" />;
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Simulation Lab"
        description="Design reproducible experiments: select a scenario, initial state, weather driver, strategy, random seed, wind shift, and sensor blackout conditions."
        tag={<Badge tone="amber">User experiment · not official evaluation</Badge>}
        actions={
          <Button variant="ghost" size="sm" onClick={resetExperiment}>
            <RotateCcw className="h-3.5 w-3.5" /> Reset lab
          </Button>
        }
      />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Card className="xl:col-span-6" title="Experiment setup" icon={<FlaskConical className="h-4 w-4" />}>
          <div className="grid gap-3 p-4 sm:grid-cols-2">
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
                disabled={blackoutOn || scenarioId !== 'CAL01'}
                aria-label="Initial state"
              >
                <option value="truth">CAL01 labelled state</option>
                <option value="reconstruction">Reconstructed from packets</option>
              </Select>
            </label>
            <label className="space-y-1 text-xs text-slate-400">
              <span>Weather driver</span>
              <Select value={weatherSource} onChange={(event) => setWeatherSource(event.target.value as WeatherSource)} className="w-full" aria-label="Weather source">
                <option value="reference">Reference stations (hourly)</option>
                <option value="packets">Scenario packets (persistence)</option>
              </Select>
            </label>
            <label className="space-y-1 text-xs text-slate-400">
              <span>Horizon</span>
              <Select value={String(horizon)} onChange={(event) => setHorizon(Number(event.target.value))} className="w-full" aria-label="Horizon">
                {[6, 12, 18, 24, 30, 36, 42, 48, 60].map((value) => (
                  <option key={value} value={value}>
                    {value} steps · {fmtMinutes(value)}
                  </option>
                ))}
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
            <div className="flex flex-col justify-end text-xs text-slate-500">
              <span>Scenario: <span className="mono text-slate-200">{scenarioId}</span></span>
              <span>Checkpoint: <span className="mono text-slate-200">step {cutoffStep} · {fmtMinutes(cutoffStep)}</span></span>
            </div>
          </div>
        </Card>

        <Card className="xl:col-span-6" title="Perturbation experiments" icon={<Wind className="h-4 w-4" />}>
          <div className="space-y-4 p-4">
            <div className="space-y-2 rounded-lg border border-ink-700 bg-ink-800/40 p-3">
              <label className="flex items-center gap-2 text-xs font-medium text-slate-300">
                <input type="checkbox" checked={windShiftOn} onChange={(event) => setWindShiftOn(event.target.checked)} className="h-3.5 w-3.5 accent-[#ffb020]" />
                Wind-shift experiment
              </label>
              <div className={`grid grid-cols-3 gap-3 ${windShiftOn ? '' : 'pointer-events-none opacity-40'}`}>
                <label className="space-y-1 text-[11px] text-slate-500">
                  <span>At step (≤ {horizon - 1})</span>
                  <input type="number" min={0} max={horizon - 1} value={effectiveOffset} onChange={(event) => setWindOffset(Math.max(0, Math.min(horizon - 1, Number(event.target.value))))} className="mono h-8 w-full rounded-md border border-ink-600 bg-ink-800 px-2 text-xs text-slate-200" />
                </label>
                <label className="space-y-1 text-[11px] text-slate-500">
                  <span>Wind from (deg)</span>
                  <input type="number" min={0} max={359} value={windFrom} onChange={(event) => setWindFrom(Number(event.target.value))} className="mono h-8 w-full rounded-md border border-ink-600 bg-ink-800 px-2 text-xs text-slate-200" />
                </label>
                <label className="space-y-1 text-[11px] text-slate-500">
                  <span>Speed (m/s)</span>
                  <input type="number" min={0} max={40} step={0.5} value={windSpeed} onChange={(event) => setWindSpeed(Number(event.target.value))} className="mono h-8 w-full rounded-md border border-ink-600 bg-ink-800 px-2 text-xs text-slate-200" />
                </label>
              </div>
            </div>

            <div className="space-y-2 rounded-lg border border-ink-700 bg-ink-800/40 p-3">
              <label className="flex items-center gap-2 text-xs font-medium text-slate-300">
                <input type="checkbox" checked={blackoutOn} onChange={(event) => setBlackoutOn(event.target.checked)} className="h-3.5 w-3.5 accent-[#38bdf8]" />
                Sensor blackout experiment (reconstructs state without chosen packets)
              </label>
              <div className={`space-y-2 ${blackoutOn ? '' : 'pointer-events-none opacity-40'}`}>
                <div className="flex flex-wrap gap-2">
                  {SOURCES.map((source) => (
                    <label key={source} className="flex cursor-pointer items-center gap-1.5 rounded-md border border-ink-600 px-2 py-1 text-[11px] text-slate-300">
                      <input type="checkbox" checked={blackoutSources.includes(source)} onChange={() => toggleSource(source)} className="h-3 w-3 accent-[#38bdf8]" />
                      {source}
                    </label>
                  ))}
                </div>
                <label className="flex items-center gap-2 text-[11px] text-slate-400">
                  <input type="checkbox" checked={blackoutWindowOn} onChange={(event) => setBlackoutWindowOn(event.target.checked)} className="h-3 w-3 accent-[#38bdf8]" />
                  Drop all thermal packets measured between steps
                  <input type="number" min={0} max={72} value={blackoutStart} onChange={(event) => setBlackoutStart(Number(event.target.value))} className="mono h-7 w-16 rounded-md border border-ink-600 bg-ink-800 px-2 text-xs" />
                  and
                  <input type="number" min={0} max={72} value={blackoutEnd} onChange={(event) => setBlackoutEnd(Number(event.target.value))} className="mono h-7 w-16 rounded-md border border-ink-600 bg-ink-800 px-2 text-xs" />
                </label>
              </div>
              {blackoutOn && (
                <div className="text-[11px] text-slate-500">
                  Blackout experiments force observation-only initialisation. {blackoutSources.length === 0 && !blackoutWindowOn ? 'With no source or window selected, all available packets are kept.' : 'Chosen sources/windows are removed before reconstruction.'}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button variant="primary" onClick={runExperiment} disabled={runner.busy} data-testid="run-experiment">
                <Play className="h-4 w-4" /> {runner.busy ? 'Running…' : 'Run experiment'}
              </Button>
              {runner.job && ['queued', 'running'].includes(runner.job.status) && (
                <Button variant="danger" onClick={() => void runner.cancel()}>
                  <Square className="h-3.5 w-3.5" /> Cancel
                </Button>
              )}
              {runner.job && <Badge tone={runner.job.status === 'completed' ? 'forest' : runner.job.status === 'failed' ? 'danger' : 'amber'}>{runner.job.status}</Badge>}
            </div>
            {runner.busy && runner.job && <ProgressBar value={runner.job.progress} />}
            {runner.error && <div className="rounded-lg border border-red-900/50 bg-red-950/30 px-3 py-2 text-xs text-red-200">{runner.error}</div>}
          </div>
        </Card>
      </div>

      <InfoNote tone="warning">
        User experiments in this lab are separate from the official CAL01 evaluation and the precomputed strategy benchmark. Wind shifts, source dropouts, and recorded seeds are shown in results so every run can be reproduced.
      </InfoNote>

      {runner.job?.status === 'completed' && result && trace && (
        <>
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-ink-700 bg-ink-850/70 px-4 py-3 text-[11px] text-slate-400">
            <Badge tone="cyan">{strategyLabel(result.strategy)}</Badge>
            <span>Scenario {result.scenario_id}</span>
            <span>· checkpoint {result.cutoff_step}</span>
            <span>· seed {result.seed}</span>
            <span>· {result.initial_mode === 'truth' ? 'CAL01 labelled initial state' : 'reconstructed initial state'}</span>
            <span>· {result.weather_source} weather</span>
            {result.wind_shift && <span>· wind shift at +{result.wind_shift.at_offset} steps → from {result.wind_shift.wind_from_deg}° at {result.wind_shift.wind_speed_ms} m/s</span>}
            {runner.job.config.blackout_sources.length > 0 && <span>· dropped sources {runner.job.config.blackout_sources.join(', ')}</span>}
            {runner.job.config.blackout_window && <span>· blackout window steps {runner.job.config.blackout_window[0]}–{runner.job.config.blackout_window[1]}</span>}
            {runner.job.from_cache && <Badge tone="neutral">cached</Badge>}
          </div>

          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4 xl:grid-cols-8">
            <Stat label="Initial affected" value={fmtNumber(result.initial_affected)} />
            <Stat label="Final affected" value={fmtNumber(result.final_affected)} tone="amber" />
            <Stat label="Newly affected" value={fmtNumber(result.newly_affected)} />
            <Stat label="Protected burnable" value={fmtNumber(result.protected_burnable_cells)} tone="forest" />
            <Stat label="Peak active" value={fmtNumber(result.peak_active)} tone="ember" />
            <Stat label="Containment" value={result.containment_step !== null ? `${result.containment_step} steps` : 'Not reached'} />
            <Stat label="Resource consumed" value={`${fmtNumber(result.resource_consumption_cells)} cells`} tone="cyan" />
            <Stat label="Travel" value={fmtDistance(result.travel_distance_m)} hint={`${result.constraint_violations} constraint violations`} />
          </div>

          <Card title="Playback controls" subtitle="Play, pause, scrub the timeline, or step through the simulation">
            <div className="space-y-3 p-4">
              <PlaybackBar
                length={trace.length}
                index={playback.index}
                playing={playback.playing}
                speed={playback.speed}
                onToggle={playback.toggle}
                onIndex={playback.setIndex}
                onSpeed={playback.setSpeed}
                onReset={playback.reset}
                caption={`${result.horizon_steps}-step experiment`}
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

      {!runner.job && !runner.busy && (
        <Card title="No experiment running" icon={<FlaskConical className="h-4 w-4" />}>
          <div className="p-4 text-xs leading-relaxed text-slate-500">
            Choose a strategy and parameters above, then run the experiment. The backend runs the seeded simulation in a bounded worker thread and streams progress. Playback uses the recorded per-step state trace.
            {!terrain.data && !terrain.error && ' Loading terrain data…'}
            {terrain.error && ' Terrain data could not be loaded, so the map will be unavailable.'}
          </div>
        </Card>
      )}
    </div>
  );
}
