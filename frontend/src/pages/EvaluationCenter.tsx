import { useMemo, useState } from 'react';
import { CheckCircle2, ClipboardCheck, Download, Package, RefreshCw, XCircle } from 'lucide-react';
import { Badge, Button, Card, ErrorState, InfoNote, LoadingState, PageHeader } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api } from '../lib/api';
import { fmtBytes, fmtNumber } from '../lib/format';

export function EvaluationCenter() {
  const center = useApi(() => api.evaluationCenter(), []);
  const [refreshing, setRefreshing] = useState(false);
  const [building, setBuilding] = useState(false);
  const [packageMessage, setPackageMessage] = useState<string | null>(null);
  const [packageError, setPackageError] = useState<string | null>(null);

  const data = center.data;

  const refreshVerification = async () => {
    setRefreshing(true);
    try {
      await api.verification(true);
      center.reload();
    } catch (cause) {
      setPackageError(cause instanceof Error ? cause.message : 'Could not refresh verification.');
    } finally {
      setRefreshing(false);
    }
  };

  const buildPackage = async () => {
    setBuilding(true);
    setPackageError(null);
    setPackageMessage(null);
    try {
      const manifest = await api.buildPackage();
      setPackageMessage(
        `Package built: ${fmtNumber(Number(manifest.file_count ?? 0))} files, ${fmtBytes(Number(manifest.size_bytes ?? 0))}. Verification: ${String(manifest.verification_status ?? 'unknown')}.`,
      );
      center.reload();
    } catch (cause) {
      setPackageError(cause instanceof Error ? cause.message : 'Could not build the submission package.');
    } finally {
      setBuilding(false);
    }
  };

  const benchmarkRows = useMemo(() => {
    if (!data) return [];
    const rows: { tag: string; strategy: string; affected: number | null; reduction: number | null; violations: number | null }[] = [];
    for (const [tag, report] of Object.entries(data.benchmarks)) {
      for (const [strategy, payload] of Object.entries(report.by_strategy)) {
        rows.push({
          tag,
          strategy,
          affected: payload.metrics.final_affected?.mean ?? null,
          reduction:
            strategy === 'none' ? 0 : (report.comparisons_vs_no_intervention[strategy]?.burned_area_reduction_pct ?? null),
          violations: payload.metrics.constraint_violations?.mean ?? null,
        });
      }
    }
    return rows;
  }, [data]);

  if (center.loading && !data) return <LoadingState label="Loading evaluation evidence…" />;
  if (center.error && !data) {
    return <ErrorState message={center.error} onRetry={center.reload} offline={center.offline} />;
  }
  if (!data) return null;
  const verification = data.verification;
  const checks = verification.checks;

  return (
    <div className="space-y-4">
      <PageHeader
        title="Evaluation Center"
        description="Requirement coverage, model validation results, simulation and resource constraint checks, data-leakage checks, blind export status, offline readiness, and submission artifacts."
        tag={
          <Badge tone={verification.status === 'ok' ? 'forest' : 'danger'}>
            {verification.status === 'ok' ? 'Core checks passing' : `${verification.failed_required_checks.length} required check(s) failed`}
          </Badge>
        }
        actions={
          <>
            <Button size="sm" onClick={() => void refreshVerification()} disabled={refreshing}>
              <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} /> Refresh checks
            </Button>
            <Button size="sm" variant="primary" onClick={() => void buildPackage()} disabled={building} data-testid="build-package">
              <Package className="h-3.5 w-3.5" /> {building ? 'Building…' : 'Build submission package'}
            </Button>
            {data.blind_export.exists && (
              <a href={api.exportUrls.blind} download>
                <Button size="sm" variant="tactical">
                  <Download className="h-3.5 w-3.5" /> Blind CSV
                </Button>
              </a>
            )}
            {data.submission && (
              <a href={api.exportUrls.package} download>
                <Button size="sm" variant="tactical">
                  <Download className="h-3.5 w-3.5" /> Submission bundle
                </Button>
              </a>
            )}
          </>
        }
      />

      {(packageMessage || packageError) && (
        <div
          className={`rounded-lg border px-4 py-3 text-xs ${
            packageError ? 'border-red-900/50 bg-red-950/30 text-red-200' : 'border-forest/35 bg-forest/5 text-forest-soft'
          }`}
          role="status"
        >
          {packageError ?? packageMessage}
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-12">
        <Card className="xl:col-span-7" title="Verification checks" subtitle={`Generated ${verification.generated_at_utc}`} icon={<ClipboardCheck className="h-4 w-4" />}>
          <div className="divide-y divide-ink-800">
            {checks.map((check) => (
              <div key={check.id} className="flex items-start gap-3 px-4 py-3">
                {check.status === 'pass' ? (
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-forest-soft" />
                ) : check.status === 'blocked' ? (
                  <InfoNote>
                    <span className="inline-flex items-center gap-1 font-medium">Blocked</span>
                  </InfoNote>
                ) : (
                  <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
                )}
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-semibold text-slate-200">{check.name}</span>
                    <Badge tone={check.status === 'pass' ? 'forest' : check.status === 'blocked' ? 'amber' : 'danger'}>
                      {check.status}
                    </Badge>
                    {!check.required && <Badge tone="neutral">non-blocking</Badge>}
                  </div>
                  <p className="mt-1 break-words text-[11px] leading-relaxed text-slate-400">{check.detail}</p>
                </div>
              </div>
            ))}
          </div>
        </Card>

        <div className="space-y-4 xl:col-span-5">
          <Card title="Blind prediction export" icon={<Download className="h-4 w-4" />}>
            <div className="space-y-2 p-4 text-xs">
              <div className="flex items-center justify-between rounded-md bg-ink-800/60 px-3 py-2">
                <span className="text-slate-500">File status</span>
                <Badge tone={data.blind_export.exists ? 'forest' : 'danger'}>{data.blind_export.exists ? 'present' : 'missing'}</Badge>
              </div>
              <div className="flex items-center justify-between rounded-md bg-ink-800/60 px-3 py-2">
                <span className="text-slate-500">Size</span>
                <span className="mono text-slate-200">{fmtBytes(data.blind_export.bytes)}</span>
              </div>
              <div className="flex items-center justify-between rounded-md bg-ink-800/60 px-3 py-2">
                <span className="text-slate-500">Determinism sidecar</span>
                <Badge tone={data.blind_export.sidecar_exists ? 'forest' : 'amber'}>{data.blind_export.sidecar_exists ? 'recorded' : 'absent'}</Badge>
              </div>
              <div className="flex items-center justify-between rounded-md bg-ink-800/60 px-3 py-2">
                <span className="text-slate-500">Schema status</span>
                <Badge tone="amber">{verification.submission_schema_status}</Badge>
              </div>
              <InfoNote>
                The official portal column schema has not been released. Exports follow the documented provisional schema with a configurable adapter in configs/submission_schema.json. Nothing is uploaded or submitted automatically.
              </InfoNote>
            </div>
          </Card>

          <Card title="Offline readiness & blockers" icon={<ClipboardCheck className="h-4 w-4" />}>
            <div className="space-y-2 p-4 text-xs leading-relaxed text-slate-400">
              <p>
                Core checks: {checks.filter((check) => check.required && check.passed).length} of {checks.filter((check) => check.required).length} required checks passed. All runtime artifacts are local files with recorded fingerprints.
              </p>
              {verification.blockers.length > 0 ? (
                verification.blockers.map((blocker) => (
                  <div key={blocker} className="rounded-lg border border-amberrisk/30 bg-amberrisk/5 px-3 py-2 text-amberrisk-soft">
                    {blocker}
                  </div>
                ))
              ) : (
                <div className="rounded-lg border border-forest/30 bg-forest/5 px-3 py-2 text-forest-soft">
                  No open blockers recorded.
                </div>
              )}
              {data.submission && (
                <div className="rounded-lg bg-ink-800/60 px-3 py-2">
                  <div className="kpi-label mb-1">Latest submission bundle</div>
                  <div>Generated {String(data.submission.generated_at_utc)}</div>
                  <div className="mono mt-0.5 break-all text-[10px] text-slate-500">
                    blind SHA-256 {String(data.submission.blind_export_sha256 ?? '—')}
                  </div>
                </div>
              )}
            </div>
          </Card>
        </div>
      </div>

      <Card title="Model validation" subtitle="CAL01 forward checkpoint holdout · selected predictors" icon={<ClipboardCheck className="h-4 w-4" />}>
        <div className="overflow-x-auto p-4">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-ink-700 text-[10px] uppercase tracking-wider text-slate-500">
                <th className="py-2 pr-4">Target</th>
                <th className="py-2 pr-4">Selected predictor</th>
                <th className="py-2 pr-4">Brier</th>
                <th className="py-2 pr-4">Log loss</th>
                <th className="py-2 pr-4">PR-AUC</th>
                <th className="py-2 pr-4">ROC-AUC</th>
                <th className="py-2 pr-4">Precision</th>
                <th className="py-2 pr-4">Recall</th>
                <th className="py-2">F1</th>
              </tr>
            </thead>
            <tbody className="mono">
              {Object.entries(data.model_validation.targets).map(([name, values]) => {
                const fusion = data.model_validation.physics_fusion;
                const fused = fusion?.holdout?.[name]?.fused_selected;
                const selected: Record<string, unknown> = fused ?? (values.selected_predictor === 'logistic' ? values.logistic : values.reconstruction_baseline);
                const weight = fusion?.fusion_weights?.[name.includes('_3') ? 'new_30m' : 'new_60m'];
                return (
                  <tr key={name} className="border-b border-ink-800">
                    <td className="py-2 pr-4 font-sans text-slate-300">{name}</td>
                    <td className="py-2 pr-4 text-tactical-soft">
                      {fused ? 'physics_fusion' : values.selected_predictor}
                      {fused && weight !== undefined ? ` (${Number(weight).toFixed(1)} weight)` : ''}
                    </td>
                    <td className="py-2 pr-4">{Number(selected.brier_score).toFixed(4)}</td>
                    <td className="py-2 pr-4">{Number(selected.log_loss).toFixed(4)}</td>
                    <td className="py-2 pr-4">{Number(selected.pr_auc).toFixed(3)}</td>
                    <td className="py-2 pr-4">{selected.roc_auc === null ? '—' : Number(selected.roc_auc).toFixed(3)}</td>
                    <td className="py-2 pr-4">{Number(selected.precision).toFixed(3)}</td>
                    <td className="py-2 pr-4">{Number(selected.recall).toFixed(3)}</td>
                    <td className="py-2">{Number(selected.f1).toFixed(3)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
            Rows for new_affected_3 and new_affected_6 show the deployed physics-fusion predictor at holdout checkpoint 66. Brier calibration improves over the reconstruction baseline, but ranking quality is weak (ROC-AUC below 0.5, precision/recall 0 at a 0.5 threshold for the fused new-spread targets). Do not use thresholded new-spread calls as operational decisions.
          </p>
          <p className="mt-2 text-[11px] leading-relaxed text-slate-500">
            Model version {String(data.model_metadata.model_version)} · seed {String(data.model_metadata.random_seed)} · authorised training scenarios {String(data.model_metadata.authorized_training_scenarios)}. The model is a synthetic-benchmark artifact, not validated for real-world wildfire prediction.
          </p>
        </div>
      </Card>

      <Card title="Strategy benchmark checks" subtitle="Constraint violations must remain zero under common random numbers">
        <div className="overflow-x-auto p-4">
          <table className="w-full max-w-3xl text-left text-xs">
            <thead>
              <tr className="border-b border-ink-700 text-[10px] uppercase tracking-wider text-slate-500">
                <th className="py-2 pr-4">Benchmark</th>
                <th className="py-2 pr-4">Strategy</th>
                <th className="py-2 pr-4">Mean final affected</th>
                <th className="py-2 pr-4">Burned-area reduction</th>
                <th className="py-2">Constraint violations</th>
              </tr>
            </thead>
            <tbody className="mono">
              {benchmarkRows.map((row) => (
                <tr key={`${row.tag}-${row.strategy}`} className="border-b border-ink-800">
                  <td className="py-2 pr-4">{row.tag}</td>
                  <td className="py-2 pr-4">{row.strategy}</td>
                  <td className="py-2 pr-4">{row.affected === null ? '—' : fmtNumber(row.affected, 1)}</td>
                  <td className={`py-2 pr-4 ${row.strategy === 'optimized' ? 'text-forest-soft' : ''}`}>
                    {row.reduction === null ? '—' : `${row.reduction.toFixed(2)}%`}
                  </td>
                  <td className="py-2">{row.violations === null ? '—' : fmtNumber(row.violations)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {benchmarkRows.length === 0 && <div className="text-xs text-slate-500">No benchmark reports found. Run `fireline benchmark --all`.</div>}
        </div>
      </Card>
    </div>
  );
}
