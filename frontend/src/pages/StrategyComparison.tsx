import { useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { BarChart3, Download, GitCompareArrows, Play, Pause, RotateCcw } from 'lucide-react';
import { GridCanvas, type GridLayer, type MapView } from '../components/GridCanvas';
import { EChart } from '../components/Charts';
import { baseChartOption, CHART_COLORS } from '../lib/chartTheme';
import { Badge, Button, Card, ErrorState, InfoNote, LoadingState, PageHeader, Select, Stat } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { usePlayback } from '../hooks/useSimulationRunner';
import { api } from '../lib/api';
import { fmtDistance, fmtMinutes, fmtNumber, fmtPercent, strategyLabel } from '../lib/format';
import type { ReplayRun } from '../lib/types';

const STRATEGY_COLORS: Record<string, string> = {
  none: CHART_COLORS.slate,
  conventional: CHART_COLORS.amber,
  optimized: CHART_COLORS.cyan,
};

function GridFromRun({
  terrain,
  run,
  step,
  label,
  view,
  onViewChange,
}: {
  terrain: ReturnType<typeof useApi<Awaited<ReturnType<typeof api.terrain>>>>['data'];
  run: ReplayRun;
  step: number;
  label: string;
  view: MapView;
  onViewChange: (view: MapView) => void;
}) {
  const traceStep = run.trace[Math.min(step, run.trace.length - 1)] ?? null;
  const layer = useMemo<GridLayer>(() => {
    if (!traceStep) return { kind: 'terrain' };
    return {
      kind: 'fire',
      active: traceStep.active,
      burned: traceStep.burned,
      suppression: traceStep.suppression,
    };
  }, [traceStep]);
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-full" style={{ backgroundColor: STRATEGY_COLORS[run.strategy] ?? '#94a3b8' }} />
          <span className="text-xs font-semibold text-slate-200">{strategyLabel(run.strategy)}</span>
        </div>
        <span className="mono text-[11px] text-slate-400">
          affected {fmtNumber(traceStep?.metrics.affected_cells ?? run.summary.initial_affected)} · active {fmtNumber(traceStep?.metrics.active_cells ?? 0)}
        </span>
      </div>
      <GridCanvas
        layer={layer}
        terrain={terrain}
        units={traceStep?.units ?? []}
        interactive={false}
        label={label}
        viewState={view}
        onViewChange={onViewChange}
      />
      {traceStep && (
        <div className="text-[11px] text-slate-500">
          Step {traceStep.step} / {run.summary.horizon_steps} · newly affected {fmtNumber(traceStep.metrics.newly_affected)} · suppressed cells {fmtNumber(traceStep.metrics.suppressed_cells)}
        </div>
      )}
    </div>
  );
}

export function StrategyComparison() {
  const [tag, setTag] = useState<'nominal' | 'wind_shift'>('nominal');
  const [seed, setSeed] = useState(2026);
  const [replayEnabled, setReplayEnabled] = useState(true);
  const [comparisonView, setComparisonView] = useState<MapView>({ scale: 1, tx: 0, ty: 0 });

  const terrain = useApi(() => api.terrain(), []);
  const nominal = useApi(() => api.benchmark('nominal'), []);
  const shifted = useApi(() => api.benchmark('wind_shift'), []);
  const report = tag === 'nominal' ? nominal.data : shifted.data;

  const replayParams = useMemo(() => {
    const params = new URLSearchParams();
    params.set('cutoff_step', String(report?.cutoff_step ?? 42));
    params.set('seed', String(seed));
    params.set('horizon_steps', String(Math.min(60, report?.horizon_steps ?? 30)));
    params.set('strategies', 'conventional,optimized');
    params.set('wind_shift', tag === 'wind_shift' ? 'true' : 'false');
    return params;
  }, [report, seed, tag]);

  const replay = useApi(() => api.replay(replayParams), [replayParams.toString()], { enabled: replayEnabled && !!report });
  const playback = usePlayback(replay.data?.runs[0]?.trace.length ?? 0);

  const affectedOption = useMemo<EChartsOption>(() => {
    const base = baseChartOption();
    if (!report) return base;
    const strategies = ['none', 'conventional', 'optimized'].filter((name) => report.by_strategy[name]);
    return {
      ...base,
      legend: { show: false },
      tooltip: { ...(base.tooltip as object), trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: 56, right: 16, top: 20, bottom: 34 },
      xAxis: { type: 'category', data: strategies.map(strategyLabel), axisLabel: { color: CHART_COLORS.text, fontSize: 10 }, axisLine: { lineStyle: { color: CHART_COLORS.grid } } },
      yAxis: { type: 'value', axisLabel: { color: CHART_COLORS.text }, splitLine: { lineStyle: { color: CHART_COLORS.grid, type: 'dashed' } } },
      series: [
        {
          type: 'bar',
          barWidth: 42,
          data: strategies.map((name) => {
            const metric = report.by_strategy[name].metrics.final_affected;
            return {
              value: metric.mean,
              itemStyle: { color: STRATEGY_COLORS[name], borderRadius: [4, 4, 0, 0] },
              // Show standard deviation in the label.
              label: {
                show: true,
                position: 'top',
                color: '#cbd5e1',
                fontSize: 10,
                formatter: `±${(metric.std ?? 0).toFixed(0)}`,
              },
            };
          }),
        },
      ],
    };
  }, [report]);

  const operationsOption = useMemo<EChartsOption>(() => {
    const base = baseChartOption();
    if (!report) return base;
    const strategies = ['none', 'conventional', 'optimized'].filter((name) => report.by_strategy[name]);
    return {
      ...base,
      grid: { left: 52, right: 52, top: 34, bottom: 34 },
      xAxis: { type: 'category', data: strategies.map(strategyLabel), axisLabel: { color: CHART_COLORS.text, fontSize: 10 }, axisLine: { lineStyle: { color: CHART_COLORS.grid } } },
      yAxis: [
        { type: 'value', name: 'km', nameTextStyle: { color: CHART_COLORS.text }, axisLabel: { color: CHART_COLORS.text }, splitLine: { lineStyle: { color: CHART_COLORS.grid, type: 'dashed' } } },
        { type: 'value', name: 'cells', nameTextStyle: { color: CHART_COLORS.text }, axisLabel: { color: CHART_COLORS.text }, splitLine: { show: false } },
      ],
      series: [
        {
          name: 'Unit travel (km)',
          type: 'bar',
          barWidth: 20,
          data: strategies.map((name) => (report.by_strategy[name].metrics.travel_distance_m.mean ?? 0) / 1000),
          itemStyle: { color: CHART_COLORS.cyan },
        },
        {
          name: 'Resource consumed (cells)',
          type: 'bar',
          yAxisIndex: 1,
          barWidth: 20,
          data: strategies.map((name) => report.by_strategy[name].metrics.resource_consumption_cells.mean ?? 0),
          itemStyle: { color: CHART_COLORS.ember },
        },
      ],
    };
  }, [report]);

  const timeSeriesOption = useMemo<EChartsOption>(() => {
    const base = baseChartOption();
    if (!replay.data) return base;
    const steps = replay.data.runs[0]?.steps ?? [];
    return {
      ...base,
      grid: { left: 52, right: 18, top: 30, bottom: 34 },
      xAxis: { type: 'category', data: steps.map((step) => `+${step.step}`), axisLabel: { color: CHART_COLORS.text, fontSize: 10 }, axisLine: { lineStyle: { color: CHART_COLORS.grid } } },
      yAxis: { type: 'value', axisLabel: { color: CHART_COLORS.text }, splitLine: { lineStyle: { color: CHART_COLORS.grid, type: 'dashed' } } },
      series: replay.data.runs.map((run) => ({
        name: strategyLabel(run.strategy),
        type: 'line',
        smooth: true,
        symbol: 'none',
        lineStyle: { width: 2, color: STRATEGY_COLORS[run.strategy] },
        itemStyle: { color: STRATEGY_COLORS[run.strategy] },
        data: run.steps.map((step) => step.affected_cells),
      })),
    };
  }, [replay.data]);

  if (nominal.loading && !nominal.data) return <LoadingState label="Loading benchmark evidence…" />;
  if (nominal.error && !nominal.data) {
    return <ErrorState message={nominal.error} onRetry={nominal.reload} offline={nominal.offline} />;
  }
  if (!report) {
    return (
      <div className="space-y-4">
        <PageHeader title="Strategy Comparison" description="Compare intervention strategies under identical initial conditions and common random numbers." />
        {tag === 'wind_shift' && shifted.error ? (
          <ErrorState message={shifted.error} onRetry={shifted.reload} offline={shifted.offline} />
        ) : (
          <LoadingState label="Loading wind-shift benchmark…" />
        )}
      </div>
    );
  }

  const none = report.by_strategy.none?.metrics;
  const conventional = report.by_strategy.conventional?.metrics;
  const optimized = report.by_strategy.optimized?.metrics;
  const comparison = report.comparisons_vs_no_intervention.optimized;
  const conventionalComparison = report.comparisons_vs_no_intervention.conventional;

  return (
    <div className="space-y-4">
      <PageHeader
        title="Strategy Benchmarking"
        description="Measured comparison of no intervention, a conventional reactive baseline, and the AI-optimised adaptive strategy under identical initial state, weather, calibration, and random seeds."
        tag={<Badge tone="amber">{report.seeds.length} seeds · common random numbers</Badge>}
        actions={
          <>
            <div className="flex items-center gap-1 rounded-lg border border-ink-700 bg-ink-850 p-1">
              <Button size="sm" variant={tag === 'nominal' ? 'primary' : 'ghost'} onClick={() => setTag('nominal')} aria-pressed={tag === 'nominal'}>
                Nominal weather
              </Button>
              <Button size="sm" variant={tag === 'wind_shift' ? 'primary' : 'ghost'} onClick={() => setTag('wind_shift')} aria-pressed={tag === 'wind_shift'}>
                Wind-shift perturbation
              </Button>
            </div>
            <a href={api.exportUrls.benchmarkJson(tag)} download>
              <Button size="sm" variant="tactical">
                <Download className="h-3.5 w-3.5" /> JSON
              </Button>
            </a>
            <a href={api.exportUrls.benchmarkCsv(tag)} download>
              <Button size="sm">
                <Download className="h-3.5 w-3.5" /> CSV
              </Button>
            </a>
          </>
        }
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          label="Optimised burned-area reduction"
          value={`${comparison?.burned_area_reduction_pct.toFixed(2) ?? '—'}%`}
          hint={`vs no intervention · ${fmtNumber(none?.final_affected.mean)} → ${fmtNumber(optimized?.final_affected.mean)} cells`}
          tone={(comparison?.burned_area_reduction_pct ?? 0) > 0 ? 'forest' : 'default'}
          icon={<GitCompareArrows className="h-4 w-4" />}
        />
        <Stat
          label="Conventional reduction"
          value={`${conventionalComparison?.burned_area_reduction_pct.toFixed(2) ?? '—'}%`}
          hint="Reactive strategy without forecast risk"
          tone="amber"
        />
        <Stat
          label="Extra protected forest"
          value={`${fmtNumber(comparison?.protected_area_gain_cells)} cells`}
          hint="Burnable cells protected versus no intervention"
          tone="forest"
        />
        <Stat
          label="Constraint violations"
          value={fmtNumber(
            (none?.constraint_violations.mean ?? 0) +
              (conventional?.constraint_violations.mean ?? 0) +
              (optimized?.constraint_violations.mean ?? 0),
          )}
          hint="Movement, capacity, and cooldown checks across all runs"
          tone="cyan"
        />
      </div>

      <InfoNote tone="warning">
        Benchmark conditions: CAL01 checkpoint {report.cutoff_step}, horizon {report.horizon_steps} steps ({fmtMinutes(report.horizon_steps)}), seeds {report.seeds.join(', ')}.
        {report.wind_shift ? ` Wind shift at +${report.wind_shift.at_offset} steps → from ${report.wind_shift.wind_from_deg}° at ${report.wind_shift.wind_speed_ms} m/s.` : ' Reference weather series.'} Synthetic benchmark only; not a real-world containment prediction.
      </InfoNote>

      <Card title="Strategy metrics" subtitle="Mean and variability across seeds">
        <div className="overflow-x-auto p-4">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-ink-700 text-[10px] uppercase tracking-wider text-slate-500">
                <th className="py-2 pr-4">Strategy</th>
                <th className="py-2 pr-4">Final affected</th>
                <th className="py-2 pr-4">Newly affected</th>
                <th className="py-2 pr-4">Protected burnable</th>
                <th className="py-2 pr-4">Peak active</th>
                <th className="py-2 pr-4">Containment</th>
                <th className="py-2 pr-4">Resources used</th>
                <th className="py-2 pr-4">Travel distance</th>
                <th className="py-2 pr-4">Coordination eff.</th>
                <th className="py-2">Violations</th>
              </tr>
            </thead>
            <tbody className="mono">
              {(['none', 'conventional', 'optimized'] as const).filter((name) => report.by_strategy[name]).map((name) => {
                const m = report.by_strategy[name].metrics;
                return (
                  <tr key={name} className="border-b border-ink-800">
                    <td className="py-2.5 pr-4 font-sans">
                      <span className="inline-flex items-center gap-2">
                        <span className="h-2 w-2 rounded-full" style={{ backgroundColor: STRATEGY_COLORS[name] }} />
                        <span className="text-slate-200">{strategyLabel(name)}</span>
                      </span>
                    </td>
                    <td className="py-2.5 pr-4">{fmtNumber(m.final_affected.mean)} ± {fmtNumber(m.final_affected.std)}</td>
                    <td className="py-2.5 pr-4">{fmtNumber(m.newly_affected.mean)}</td>
                    <td className="py-2.5 pr-4">{fmtNumber(m.protected_burnable_cells.mean)}</td>
                    <td className="py-2.5 pr-4">{fmtNumber(m.peak_active.mean)}</td>
                    <td className="py-2.5 pr-4">{m.containment_step.mean === null ? 'Not reached' : `${m.containment_step.mean.toFixed(1)} steps`}</td>
                    <td className="py-2.5 pr-4">{fmtNumber(m.resource_consumption_cells.mean)} cells</td>
                    <td className="py-2.5 pr-4">{fmtDistance(m.travel_distance_m.mean)}</td>
                    <td className="py-2.5 pr-4">{fmtPercent(m.coordination_efficiency.mean, 1)}</td>
                    <td className="py-2.5">{fmtNumber(m.constraint_violations.mean)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
            Containment time is the first step with zero active burning cells that is not followed by re-ignition; it is not reached within {report.horizon_steps} steps in these runs. Coordination efficiency is the fraction of treated cells that remain unaffected at the horizon. Mean ± population standard deviation across {report.seeds.length} seeds.
          </p>
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Final affected area" subtitle="Lower is better · mean with ± std label" icon={<BarChart3 className="h-4 w-4" />}>
          <div className="p-4">
            <EChart option={affectedOption} height={280} />
          </div>
        </Card>
        <Card title="Operational cost" subtitle="Unit travel distance and resource consumption" icon={<BarChart3 className="h-4 w-4" />}>
          <div className="p-4">
            <EChart option={operationsOption} height={280} />
          </div>
        </Card>
      </div>

      <Card
        title="Synchronized strategy replay"
        subtitle={`Identical checkpoint ${report.cutoff_step}, weather, and seed · interactive timeline`}
        icon={<GitCompareArrows className="h-4 w-4" />}
        action={
          <div className="flex items-center gap-2">
            <label className="flex items-center gap-1.5 text-[11px] text-slate-400">
              Seed
              <Select value={String(seed)} onChange={(event) => setSeed(Number(event.target.value))} className="h-8 text-xs" aria-label="Replay seed">
                {report.seeds.map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </Select>
            </label>
            <Button
              size="sm"
              variant={replayEnabled ? 'tactical' : 'secondary'}
              onClick={() => setReplayEnabled((value) => !value)}
            >
              {replayEnabled ? 'Replay enabled' : 'Load replay'}
            </Button>
          </div>
        }
      >
        <div className="space-y-4 p-4">
          {!replayEnabled && <InfoNote>Enable replay to run the two strategies with full traces. This takes a few seconds on CPU.</InfoNote>}
          {replayEnabled && replay.loading && !replay.data && (
            <div className="text-xs text-slate-500">Running both strategies with identical conditions…</div>
          )}
          {replayEnabled && replay.error && !replay.data && (
            <ErrorState message={replay.error} onRetry={replay.reload} offline={replay.offline} />
          )}
          {replay.data && (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="ghost" size="icon" onClick={playback.reset} aria-label="Reset synchronized playback">
                  <RotateCcw className="h-4 w-4" />
                </Button>
                <Button variant="primary" size="icon" onClick={playback.toggle} aria-label={playback.playing ? 'Pause synchronized playback' : 'Play synchronized playback'}>
                  {playback.playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
                </Button>
                <div className="mono text-sm text-slate-200">
                  Step {playback.index} / {(replay.data.runs[0]?.trace.length ?? 1) - 1}
                </div>
                <input
                  type="range"
                  min={0}
                  max={Math.max(0, (replay.data.runs[0]?.trace.length ?? 1) - 1)}
                  value={playback.index}
                  onChange={(event) => playback.setIndex(Number(event.target.value))}
                  aria-label="Synchronized timeline"
                  className="h-1.5 min-w-[160px] flex-1 cursor-pointer appearance-none rounded-full bg-ink-700 accent-[#ff6b2c]"
                />
                <Badge tone="amber">seed {replay.data.seed}</Badge>
                {replay.data.wind_shift && <Badge tone="amber">wind shift</Badge>}
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                {replay.data.runs.map((run) => (
                  <GridFromRun
                    key={run.strategy}
                    terrain={terrain.data}
                    run={run}
                    step={playback.index}
                    label={`${strategyLabel(run.strategy)} replay map at step ${playback.index}`}
                    view={comparisonView}
                    onViewChange={setComparisonView}
                  />
                ))}
              </div>
              <div className="rounded-lg border border-ink-700 bg-ink-800/40 p-4">
                <div className="mb-2 text-xs font-semibold text-slate-200">Cumulative affected over time</div>
                <EChart option={timeSeriesOption} height={220} />
              </div>
            </>
          )}
        </div>
      </Card>

      {comparison && (
        <Card title="Paired seed comparison" subtitle="Same random numbers per seed; lower affected cells are better">
          <div className="overflow-x-auto p-4">
            <table className="w-full max-w-xl text-left text-xs">
              <thead>
                <tr className="border-b border-ink-700 text-[10px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-4">Seed</th>
                  <th className="py-2 pr-4">No intervention</th>
                  <th className="py-2 pr-4">Optimised</th>
                  <th className="py-2">Difference</th>
                </tr>
              </thead>
              <tbody className="mono">
                {comparison.paired_final_affected_difference.map((row) => (
                  <tr key={row.seed} className="border-b border-ink-800">
                    <td className="py-2 pr-4">{row.seed}</td>
                    <td className="py-2 pr-4">{fmtNumber(row.none)}</td>
                    <td className="py-2 pr-4">{fmtNumber(row.strategy)}</td>
                    <td className={`py-2 ${row.strategy <= row.none ? 'text-forest-soft' : 'text-red-300'}`}>
                      {row.strategy - row.none > 0 ? '+' : ''}
                      {fmtNumber(row.strategy - row.none)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
              Measured with {report.seeds.length} common seeds; the reported improvement is the mean difference, not a cherry-picked run. Optimisation is a bounded receding-horizon heuristic and is not claimed to be globally optimal.
            </p>
          </div>
        </Card>
      )}
    </div>
  );
}
