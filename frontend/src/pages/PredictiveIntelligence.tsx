import { useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { BarChart3, BrainCircuit, Gauge } from 'lucide-react';
import { GridCanvas, type GridLayer } from '../components/GridCanvas';
import { CellInspector, Legend, type InspectorRow } from '../components/CellInspector';
import { EChart } from '../components/Charts';
import { baseChartOption, CHART_COLORS } from '../lib/chartTheme';
import { Badge, Card, ErrorState, InfoNote, LoadingState, PageHeader } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api } from '../lib/api';
import { fmtNumber, fmtProbability } from '../lib/format';
import { useAppStore } from '../store/useAppStore';

type TargetId = 'burning_now' | 'affected_now' | 'new_affected_3' | 'new_affected_6';

const TARGETS: {
  id: TargetId;
  label: string;
  column:
    | 'probability_active_burning'
    | 'probability_cumulative_affected'
    | 'probability_new_affected_30m'
    | 'probability_new_affected_60m';
  ramp: 'ember' | 'risk';
  description: string;
}[] = [
  {
    id: 'burning_now',
    label: 'Active burning now',
    column: 'probability_active_burning',
    ramp: 'ember',
    description: 'Probability that the cell is actively burning at the checkpoint.',
  },
  {
    id: 'affected_now',
    label: 'Cumulative affected now',
    column: 'probability_cumulative_affected',
    ramp: 'ember',
    description: 'Probability that the cell has already been affected by fire.',
  },
  {
    id: 'new_affected_3',
    label: 'New spread · 30 min',
    column: 'probability_new_affected_30m',
    ramp: 'risk',
    description: 'Probability that an unaffected cell becomes affected within 30 minutes.',
  },
  {
    id: 'new_affected_6',
    label: 'New spread · 60 min',
    column: 'probability_new_affected_60m',
    ramp: 'risk',
    description: 'Probability that an unaffected cell becomes affected within 60 minutes.',
  },
];

export function PredictiveIntelligence() {
  const scenarioId = useAppStore((state) => state.scenarioId);
  const cutoffStep = useAppStore((state) => state.cutoffStep);
  const [targetId, setTargetId] = useState<TargetId>('new_affected_6');
  const [selected, setSelected] = useState<number | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);
  const [showPhysics, setShowPhysics] = useState(false);

  const terrain = useApi(() => api.terrain(), []);
  const blackout = useApi(() => api.blackout(scenarioId, cutoffStep), [scenarioId, cutoffStep]);
  const forecast = useApi(() => api.forecast(scenarioId, cutoffStep), [scenarioId, cutoffStep]);
  const evaluation = useApi(() => api.evaluationCenter(), []);
  const evalTargets = useMemo(
    () => evaluation.data?.model_validation.targets ?? {},
    [evaluation.data],
  );

  const target = TARGETS.find((item) => item.id === targetId) ?? TARGETS[3];
  const showPhysicsOption = showPhysics && !!(forecast.data?.cells.physics_calibrated_new_30m && targetId.startsWith('new'));

  const layer = useMemo<GridLayer>(() => {
    if (!forecast.data) return { kind: 'terrain' };
    const cells = forecast.data.cells;
    let values = cells[target.column];
    if (showPhysics && targetId === 'new_affected_3' && cells.physics_calibrated_new_30m) {
      values = cells.physics_calibrated_new_30m;
    }
    if (showPhysics && targetId === 'new_affected_6' && cells.physics_calibrated_new_60m) {
      values = cells.physics_calibrated_new_60m;
    }
    return {
      kind: 'probability',
      values,
      ramp: target.ramp,
      showBlackout: blackout.data?.cells.blackout_mask,
      visibleThreshold: 0.012,
    };
  }, [blackout.data, forecast.data, showPhysics, target, targetId]);

  const distribution = useMemo(() => {
    if (!forecast.data) return [];
    const values = forecast.data.cells[target.column];
    const bins = new Array<number>(10).fill(0);
    for (const value of values) {
      const bin = Math.min(9, Math.max(0, Math.floor(value * 10)));
      bins[bin] += 1;
    }
    return bins;
  }, [forecast.data, target]);

  const importanceOption = useMemo<EChartsOption>(() => {
    const base = baseChartOption();
    const entries = forecast.data?.model.feature_importance?.[targetId] ?? [];
    const top = entries.slice(0, 12).reverse();
    const importanceValue = (entry: (typeof top)[number]) =>
      entry.feature_importance ?? entry.absolute_coefficient ?? entry.coefficient ?? 0;
    return {
      ...base,
      grid: { left: 150, right: 24, top: 12, bottom: 24 },
      tooltip: { ...(base.tooltip as object), trigger: 'axis', axisPointer: { type: 'shadow' } },
      xAxis: { type: 'value', axisLabel: { color: CHART_COLORS.text }, splitLine: { lineStyle: { color: CHART_COLORS.grid, type: 'dashed' } } },
      yAxis: { type: 'category', data: top.map((entry) => entry.feature.replace('numeric__', '').replace('category__', '')), axisLabel: { color: CHART_COLORS.text, fontSize: 10 } },
      series: [
        {
          type: 'bar',
          data: top.map((entry) => ({
            value: importanceValue(entry),
            itemStyle: { color: CHART_COLORS.ember },
          })),
          barWidth: 10,
        },
      ],
    };
  }, [forecast.data, targetId]);

  const distributionOption = useMemo<EChartsOption>(() => {
    const base = baseChartOption();
    return {
      ...base,
      legend: { show: false },
      xAxis: {
        type: 'category',
        data: ['0–10%', '10–20%', '20–30%', '30–40%', '40–50%', '50–60%', '60–70%', '70–80%', '80–90%', '90–100%'],
        axisLabel: { color: CHART_COLORS.text, fontSize: 9 },
        axisLine: { lineStyle: { color: CHART_COLORS.grid } },
      },
      yAxis: { type: 'value', axisLabel: { color: CHART_COLORS.text }, splitLine: { lineStyle: { color: CHART_COLORS.grid, type: 'dashed' } } },
      series: [{ type: 'bar', data: distribution, itemStyle: { color: CHART_COLORS.amber }, barWidth: '62%' }],
    };
  }, [distribution]);

  const brierOption = useMemo<EChartsOption>(() => {
    const base = baseChartOption();
    const holdout = forecast.data?.model.fusion_holdout ?? {};
    const labels = ['30 min', '60 min'];
    const baseline = [holdout.new_affected_3?.brier_ml ?? 0, holdout.new_affected_6?.brier_ml ?? 0];
    const physics = [holdout.new_affected_3?.brier_physics_calibrated ?? 0, holdout.new_affected_6?.brier_physics_calibrated ?? 0];
    const fused = [holdout.new_affected_3?.brier_fused ?? 0, holdout.new_affected_6?.brier_fused ?? 0];
    return {
      ...base,
      xAxis: { type: 'category', data: labels, axisLabel: { color: CHART_COLORS.text }, axisLine: { lineStyle: { color: CHART_COLORS.grid } } },
      yAxis: { type: 'value', axisLabel: { color: CHART_COLORS.text }, splitLine: { lineStyle: { color: CHART_COLORS.grid, type: 'dashed' } } },
      series: [
        { name: 'Selected ML', type: 'bar', data: baseline, itemStyle: { color: CHART_COLORS.slate }, barWidth: 14 },
        { name: 'Calibrated physics', type: 'bar', data: physics, itemStyle: { color: CHART_COLORS.ember }, barWidth: 14 },
        { name: 'Fused (selected)', type: 'bar', data: fused, itemStyle: { color: CHART_COLORS.cyan }, barWidth: 14 },
      ],
    };
  }, [forecast.data]);

  const calibrationOption = useMemo<EChartsOption>(() => {
    const base = baseChartOption();
    const metrics = evalTargets[targetId]?.inspected_checkpoint_66 as
      | { calibration_curve?: { mean_predicted_probability: number; observed_frequency: number }[] }
      | undefined;
    const points = metrics?.calibration_curve ?? [];
    return {
      ...base,
      xAxis: { type: 'value', min: 0, max: 1, name: 'Predicted', axisLabel: { color: CHART_COLORS.text }, splitLine: { lineStyle: { color: CHART_COLORS.grid } } },
      yAxis: { type: 'value', min: 0, max: 1, name: 'Observed', axisLabel: { color: CHART_COLORS.text }, splitLine: { lineStyle: { color: CHART_COLORS.grid } } },
      series: [
        { name: 'Ideal', type: 'line', data: [[0, 0], [1, 1]], showSymbol: false, lineStyle: { color: CHART_COLORS.slate, type: 'dashed' } },
        { name: 'Model', type: 'line', data: points.map((point) => [point.mean_predicted_probability, point.observed_frequency]), symbolSize: 6, lineStyle: { color: CHART_COLORS.cyan } },
      ],
    };
  }, [evalTargets, targetId]);

  const precisionRecallOption = useMemo<EChartsOption>(() => {
    const base = baseChartOption();
    const metrics = evalTargets[targetId]?.inspected_checkpoint_66 as
      | { precision_recall_curve?: { precision: number; recall: number }[] }
      | undefined;
    const points = metrics?.precision_recall_curve ?? [];
    return {
      ...base,
      xAxis: { type: 'value', min: 0, max: 1, name: 'Recall', axisLabel: { color: CHART_COLORS.text }, splitLine: { lineStyle: { color: CHART_COLORS.grid } } },
      yAxis: { type: 'value', min: 0, max: 1, name: 'Precision', axisLabel: { color: CHART_COLORS.text }, splitLine: { lineStyle: { color: CHART_COLORS.grid } } },
      series: [{ name: 'PR curve', type: 'line', data: points.map((point) => [point.recall, point.precision]), showSymbol: false, lineStyle: { color: CHART_COLORS.amber } }],
    };
  }, [evalTargets, targetId]);

  const rows = useMemo<InspectorRow[]>(() => {
    if (selected === null || !forecast.data || !terrain.data) return [];
    const index = selected;
    const c = forecast.data.cells;
    const extra: InspectorRow[] = [];
    if (targetId.startsWith('new')) {
      extra.push(
        { label: 'Calibrated physics 30m', value: c.physics_calibrated_new_30m ? fmtProbability(c.physics_calibrated_new_30m[index]) : '—', tone: 'cyan' },
        { label: 'Calibrated physics 60m', value: c.physics_calibrated_new_60m ? fmtProbability(c.physics_calibrated_new_60m[index]) : '—', tone: 'cyan' },
      );
    }
    return [
      { label: 'Active burning', value: fmtProbability(c.probability_active_burning[index]), tone: 'ember' },
      { label: 'Cumulative affected', value: fmtProbability(c.probability_cumulative_affected[index]), tone: 'amber' },
      { label: 'New spread 30 min', value: fmtProbability(c.probability_new_affected_30m[index]), tone: 'amber' },
      { label: 'New spread 60 min', value: fmtProbability(c.probability_new_affected_60m[index]), tone: 'amber' },
      ...extra,
      { label: 'Thermal evidence', value: fmtProbability(c.thermal_current[index], 3) },
      { label: 'Thermal peak', value: fmtProbability(c.thermal_peak[index], 3) },
      { label: 'Observation age', value: `${fmtNumber(c.observation_age_steps[index], 1)} steps` },
      { label: 'Source count', value: String(c.source_count[index]) },
      { label: 'Source reliability', value: fmtProbability(c.sensor_reliability[index], 2) },
      { label: 'Source conflict', value: fmtProbability(c.sensor_conflict[index], 2) },
      { label: 'Observation confidence', value: fmtProbability(c.observation_confidence[index], 2) },
      { label: 'State confidence', value: fmtProbability(c.state_confidence[index], 2) },
      { label: 'Uncertainty', value: fmtProbability(c.uncertainty[index], 2) },
      { label: 'Elevation', value: `${fmtNumber(terrain.data.elevation_m[index], 0)} m` },
      { label: 'Fuel moisture', value: fmtProbability(terrain.data.fuel_moisture[index], 2) },
    ];
  }, [forecast.data, selected, targetId, terrain.data]);

  if (forecast.loading && !forecast.data) return <LoadingState label="Loading probabilistic forecast…" />;
  if (forecast.error && !forecast.data) {
    return <ErrorState message={forecast.error} onRetry={forecast.reload} offline={forecast.offline} />;
  }
  const data = forecast.data;
  if (!data) return null;
  const summary = data.summary;
  const targetKey = targetId;

  return (
    <div className="space-y-4">
      <PageHeader
        title="Predictive Intelligence"
        description="Cell-level probabilities for active burning, cumulative affected state, and new spread within 30 and 60 minutes, with calibration and feature evidence."
        tag={
          <Badge tone={data.in_sample_calibration_scenario ? 'amber' : 'cyan'}>
            {data.in_sample_calibration_scenario ? 'CAL01 · calibration scenario' : `${data.scenario_id} · blind scenario`}
          </Badge>
        }
      />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Card
          className="xl:col-span-8"
          title={target.label}
          subtitle={target.description}
          icon={<BrainCircuit className="h-4 w-4" />}
          action={
            targetId.startsWith('new') && data.cells.physics_calibrated_new_60m ? (
              <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-400">
                <input
                  type="checkbox"
                  checked={showPhysics}
                  onChange={(event) => setShowPhysics(event.target.checked)}
                  className="h-3.5 w-3.5 accent-[#38bdf8]"
                />
                Show calibrated physics layer
              </label>
            ) : undefined
          }
        >
          <div className="space-y-3 p-4">
            <div className="flex flex-wrap gap-1" role="tablist" aria-label="Forecast target">
              {TARGETS.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  aria-selected={targetId === item.id}
                  onClick={() => setTargetId(item.id)}
                  className={`rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                    targetId === item.id
                      ? 'bg-ember/15 text-ember-soft ring-1 ring-inset ring-ember/40'
                      : 'text-slate-400 hover:bg-ink-750 hover:text-slate-200'
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>
            <GridCanvas
              layer={layer}
              terrain={terrain.data}
              selectedIndex={selected}
              onSelect={setSelected}
              onHover={setHovered}
              label={`Forecast probability map: ${target.label}${showPhysicsOption ? ' (calibrated physics layer)' : ''}`}
            />
            <Legend
              title="Legend"
              items={[
                ...(target.ramp === 'risk'
                  ? [
                      { color: '#c98c1f', label: 'Low new-spread risk' },
                      { color: '#ff6b2c', label: 'High new-spread risk' },
                    ]
                  : [
                      { color: '#ffb020', label: 'Low burning/affected probability' },
                      { color: '#ff6b2c', label: 'High burning/affected probability' },
                    ]),
                { color: '#2f9e6e', label: 'Terrain · no positive probability' },
                { color: '#4b5563', label: 'No observation', pattern: 'hatch' as const },
              ]}
            />
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg bg-ink-800/60 p-3">
                <div className="kpi-label">Mean active</div>
                <div className="mono mt-1 text-lg text-ember-soft">{(summary.mean_active_burning * 100).toFixed(2)}%</div>
              </div>
              <div className="rounded-lg bg-ink-800/60 p-3">
                <div className="kpi-label">Mean affected</div>
                <div className="mono mt-1 text-lg text-amberrisk-soft">{(summary.mean_cumulative_affected * 100).toFixed(2)}%</div>
              </div>
              <div className="rounded-lg bg-ink-800/60 p-3">
                <div className="kpi-label">Mean new 30 min</div>
                <div className="mono mt-1 text-lg text-amberrisk-soft">{(summary.mean_new_affected_30m * 100).toFixed(2)}%</div>
              </div>
              <div className="rounded-lg bg-ink-800/60 p-3">
                <div className="kpi-label">Mean new 60 min</div>
                <div className="mono mt-1 text-lg text-amberrisk-soft">{(summary.mean_new_affected_60m * 100).toFixed(2)}%</div>
              </div>
            </div>
          </div>
        </Card>

        <div className="space-y-4 xl:col-span-4">
          <Card title="Model & provenance" icon={<Gauge className="h-4 w-4" />}>
            <div className="space-y-2 p-4 text-xs text-slate-400">
              <div className="flex items-center justify-between">
                <span>Model version</span>
                <span className="mono text-slate-200">{data.model.model_version}</span>
              </div>
              <div className="flex items-center justify-between">
                <span>Training scenarios</span>
                <span className="mono text-slate-200">{data.model.authorized_training_scenarios.join(', ')}</span>
              </div>
              <div className="space-y-1.5 pt-1">
                {Object.entries(data.model.selected_predictors).map(([name, predictor]) => (
                  <div key={name} className="flex items-center justify-between rounded-md bg-ink-800/60 px-2.5 py-1.5">
                    <span>{name}</span>
                    <Badge tone={predictor === 'logistic' ? 'cyan' : 'neutral'}>{predictor}</Badge>
                  </div>
                ))}
              </div>
              <InfoNote tone="warning">{data.model.note}</InfoNote>
            </div>
          </Card>

          <Card title="Cell prediction drivers" icon={<BrainCircuit className="h-4 w-4" />}>
            <div className="p-4">
              <CellInspector
                index={selected ?? hovered}
                rows={rows}
                emptyHint="Select a cell to see its probabilities and the reconstruction features that drive them."
                footer={
                  selected !== null
                    ? 'Long observation age lowers confidence. High source conflict raises uncertainty. Thermal evidence is weighted by source reliability and agreement.'
                    : undefined
                }
              />
            </div>
          </Card>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Feature importance" subtitle={`Persisted selected model · ${target.label}`} icon={<BarChart3 className="h-4 w-4" />}>
          <div className="p-4">
            <EChart option={importanceOption} height={300} />
            <p className="mt-2 text-[11px] leading-relaxed text-slate-500">
              Importance is model-specific: absolute standardised coefficients for logistic models and impurity importance for tree ensembles.
            </p>
          </div>
        </Card>
        <Card title="Forecast probability distribution" subtitle="All 4,096 cells at the selected checkpoint" icon={<BarChart3 className="h-4 w-4" />}>
          <div className="p-4">
            <EChart option={distributionOption} height={300} />
          </div>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card
          title="New-spread calibration"
          subtitle="CAL01 checkpoint 66 · previously inspected regression evidence"
          icon={<Gauge className="h-4 w-4" />}
          action={<Badge tone="forest">Physics fusion validated</Badge>}
        >
          <div className="p-4">
            <EChart option={brierOption} height={260} />
            <div className="mt-2 grid grid-cols-2 gap-3 text-xs">
              {Object.entries(data.model.fusion_holdout).map(([name, metrics]) => (
                <div key={name} className="rounded-lg bg-ink-800/60 p-3">
                  <div className="kpi-label">{name.replace('_', ' ')}</div>
                  <div className="mono mt-1 text-slate-200">Brier {metrics.brier_fused.toFixed(4)}</div>
                  <div className="mt-0.5 text-forest-soft">
                    Physics weight {(metrics.physics_weight * 100).toFixed(0)}% · PR-AUC {metrics.pr_auc_fused.toFixed(3)}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </Card>

        <Card title="Validation metrics" subtitle="Rolling-origin selection · checkpoint 66 previously inspected" icon={<Gauge className="h-4 w-4" />}>
          <div className="overflow-x-auto p-4">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-ink-700 text-[10px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-3">Target</th>
                  <th className="py-2 pr-3">Predictor</th>
                  <th className="py-2 pr-3">Brier</th>
                  <th className="py-2 pr-3">Log loss</th>
                  <th className="py-2 pr-3">PR-AUC</th>
                  <th className="py-2 pr-3">Recall</th>
                  <th className="py-2">F1</th>
                </tr>
              </thead>
              <tbody className="mono">
                {Object.entries(evalTargets).map(([name, values]) => {
                  const selected = values.inspected_checkpoint_66;
                  return (
                    <tr key={name} className="border-b border-ink-800">
                      <td className="py-2 pr-3 font-sans text-slate-300">{name}</td>
                      <td className="py-2 pr-3 text-[10px] text-tactical-soft">{values.selected_predictor}</td>
                      <td className="py-2 pr-3">{Number(selected.brier_score).toFixed(4)}</td>
                      <td className="py-2 pr-3">{Number(selected.log_loss).toFixed(4)}</td>
                      <td className="py-2 pr-3">{Number(selected.pr_auc).toFixed(3)}</td>
                      <td className="py-2 pr-3">{Number(selected.recall).toFixed(3)}</td>
                      <td className="py-2">{Number(selected.f1).toFixed(3)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
              Operating thresholds were selected only from rolling development folds. Checkpoint 66 is regression evidence, not an independent generalisation claim. Target shown above: {targetKey}.
            </p>
          </div>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Calibration curve" subtitle="Checkpoint 66 · previously inspected" icon={<Gauge className="h-4 w-4" />}>
          <div className="p-4"><EChart option={calibrationOption} height={280} /></div>
        </Card>
        <Card title="Precision–recall curve" subtitle={`Selected threshold · ${target.label}`} icon={<BarChart3 className="h-4 w-4" />}>
          <div className="p-4"><EChart option={precisionRecallOption} height={280} /></div>
        </Card>
      </div>
    </div>
  );
}
