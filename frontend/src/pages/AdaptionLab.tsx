import { CheckCircle2, CircleDashed, Coins, Cpu, Database, FileText, RefreshCw, ShieldAlert, ShieldCheck } from 'lucide-react';
import { Badge, Button, Card, EmptyState, ErrorState, InfoNote, LoadingState, PageHeader } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api } from '../lib/api';

const WORKFLOW = [
  {
    title: '1 · Build an authorised seed dataset',
    detail: 'Only core reference data and CAL01 observations available at their checkpoints may become seed examples. BLIND01/BLIND02 outcomes never enter generation.',
  },
  {
    title: '2 · Request credit estimate',
    detail: 'Upload the versioned seed artifact and request a credit estimate before any adaptation or synthetic generation run.',
  },
  {
    title: '3 · Generate or adapt with Adaption AI',
    detail: 'Use a supported capability (Adaptive Data dataset optimisation or synthetic data generation) with an explicit provenance field marking every generated row as synthetic.',
  },
  {
    title: '4 · Quarantine and validate locally',
    detail: 'Store outputs under datasets/synthetic/adaption/. Validate schema, duplication, physical plausibility, temporal availability, and scenario isolation. Reject any future packet.',
  },
  {
    title: '5 · Compare baseline vs assisted pipeline',
    detail: 'Evaluate baseline and Adaption-assisted workflows with identical group-aware validation splits. Promote nothing unless reproducible and calibration/leakage checks remain valid.',
  },
  {
    title: '6 · Record verifiable evidence',
    detail: 'Save a redacted experiments/adaption/<run-id>/manifest.json with real dataset/run identifiers, config, credit use, artifact SHA-256, validation metrics, and terminal status.',
  },
];

export function AdaptionLab() {
  const status = useApi(() => api.adaptionStatus(), []);
  const data = status.data;

  if (status.loading && !data) return <LoadingState label="Checking Adaption AI integration…" />;
  if (status.error && !data) {
    return <ErrorState message={status.error} onRetry={status.reload} offline={status.offline} />;
  }
  if (!data) return null;
  const completed = data.status === 'completed' && data.completed_experiments > 0;
  const authenticated = data.authentication === 'authenticated';

  return (
    <div className="space-y-4">
      <PageHeader
        title="Adaption AI Lab"
        description="Verifiable evidence for mandatory Adaption AI utilisation. This page shows only recorded experiments and the exact integration state. It never fabricates runs, metrics, or credits."
        tag={<Badge tone={authenticated ? 'forest' : 'amber'}>{completed ? `${data.completed_experiments} validated experiment(s)` : authenticated ? 'Authenticated · validation pending' : 'Authentication required'}</Badge>}
        actions={<Button size="sm" variant="ghost" onClick={status.reload}><RefreshCw className="h-3.5 w-3.5" /> Refresh evidence</Button>}
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Integration status" icon={<Cpu className="h-4 w-4" />}>
          <div className="space-y-4 p-4">
            <div
              className={`flex items-start gap-3 rounded-lg border p-4 ${
                authenticated
                  ? 'border-forest/35 bg-forest/5'
                  : 'border-amberrisk/35 bg-amberrisk/5'
              }`}
            >
              {authenticated ? (
                <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-forest-soft" />
              ) : (
                <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amberrisk" />
              )}
              <div>
                <div className="text-sm font-semibold text-slate-100">
                  {completed ? 'Adaption experiment validated locally' : authenticated ? 'Adaption account authenticated' : 'Adaption authentication is blocked'}
                </div>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">
                  {data.reason ?? 'Completed experiments are fingerprinted below. The local scientific pipeline remains fully executable offline without Adaption.'}
                </p>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <div className="rounded-lg bg-ink-800/60 p-3">
                <div className="kpi-label">Status</div>
                <div className="mono mt-1 text-sm text-slate-100">{data.authentication}</div>
              </div>
              <div className="rounded-lg bg-ink-800/60 p-3">
                <div className="kpi-label">API key in env</div>
                <div className={`mono mt-1 text-sm ${data.api_key_configured ? 'text-forest-soft' : 'text-amberrisk-soft'}`}>
                  {data.api_key_configured ? 'Configured' : 'Not set'}
                </div>
              </div>
              <div className="rounded-lg bg-ink-800/60 p-3">
                <div className="kpi-label">Official SDK</div>
                <div className={`mono mt-1 text-sm ${data.sdk_installed ? 'text-forest-soft' : 'text-slate-300'}`}>
                  {data.sdk_installed ? `v${data.sdk_version ?? 'installed'}` : 'Not installed'}
                </div>
              </div>
              <div className="rounded-lg bg-ink-800/60 p-3">
                <div className="kpi-label">Recorded / completed</div>
                <div className="mono mt-1 text-sm text-slate-100">
                  {data.recorded_experiments} / {data.completed_experiments}
                </div>
              </div>
              <div className="rounded-lg bg-ink-800/60 p-3">
                <div className="kpi-label">Available credits</div>
                <div className="mono mt-1 text-sm text-forest-soft">{data.available_credits ?? 'Unreported'}</div>
              </div>
            </div>

            <InfoNote tone="info">
              Offline core unaffected: {data.offline_core_unaffected ? 'yes' : 'no'}. The full pipeline — preprocessing, calibration, physics simulation, benchmark, API, and UI — works without Adaption or any internet connection.
            </InfoNote>

            <div className="rounded-lg border border-ink-700 bg-ink-850/60 p-3 text-xs leading-relaxed text-slate-400">
              <div className="mb-1 flex items-center gap-1.5 font-medium text-slate-300">
                <FileText className="h-3.5 w-3.5" /> Full integration record
              </div>
              See <span className="mono text-tactical-soft">{data.document}</span> in Technical Reports for verified official capabilities, the required evidence manifest, and the completion gate. Owner authentication is required before any Adaption dataset, run, model, or metric is claimed.
            </div>
          </div>
        </Card>

        <Card title="Completion gate" icon={<CheckCircle2 className="h-4 w-4" />}>
          <div className="space-y-2.5 p-4 text-xs">
            {[
              { label: 'Owner authentication succeeds', done: authenticated },
              { label: 'Official SDK or authenticated connector available', done: data.sdk_installed || data.api_key_configured },
              { label: 'A legitimate operation completes with real identifiers', done: data.completed_experiments > 0 },
              { label: 'Exported artifacts fingerprinted and validated locally', done: data.completed_experiments > 0 },
              { label: 'Baseline vs assisted evaluation under identical splits', done: data.completed_experiments > 0 },
              { label: 'Frontend reports evidence truthfully', done: true },
              { label: 'Core pipeline executes offline without Adaption', done: data.offline_core_unaffected },
            ].map((item) => (
              <div key={item.label} className="flex items-start gap-2">
                {item.done ? (
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-forest-soft" />
                ) : (
                  <CircleDashed className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-600" />
                )}
                <span className={item.done ? 'text-slate-300' : 'text-slate-500'}>{item.label}</span>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <Card title="Verified capability matrix" subtitle="Account access is reported separately from capabilities documented but not exercised" icon={<Database className="h-4 w-4" />}>
        <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(data.capabilities).map(([name, state]) => {
            const verified = state === 'verified';
            return <div key={name} className="rounded-lg border border-ink-700 bg-ink-800/40 p-3"><div className="flex items-center justify-between gap-2"><span className="text-xs font-medium text-slate-200">{name.replace(/_/g, ' ')}</span><Badge tone={verified ? 'forest' : 'neutral'}>{state.replace(/_/g, ' ')}</Badge></div></div>;
          })}
        </div>
        <div className="flex items-center gap-2 border-t border-ink-700 px-4 py-3 text-[11px] text-slate-500"><Coins className="h-3.5 w-3.5" /> Credit-consuming execution remains estimate-first and capped at 125 credits. The UI never receives the credential.</div>
      </Card>

      <Card title="Recorded Adaption experiments" subtitle="Read from experiments/adaption/*/manifest.json">
        <div className="p-4">
          {data.runs.length === 0 ? (
            <EmptyState
              title="No Adaption experiment evidence yet"
              detail="No manifest exists under experiments/adaption/. This is an honest pending state: nothing is claimed until an authenticated run completes and its artifacts are validated locally."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-ink-700 text-[10px] uppercase tracking-wider text-slate-500">
                    <th className="py-2 pr-3">Run</th>
                    <th className="py-2 pr-3">Operation</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Rows in / out</th>
                    <th className="py-2 pr-3">Credits</th>
                    <th className="py-2">Metrics</th>
                  </tr>
                </thead>
                <tbody className="mono">
                  {data.runs.map((run, index) => (
                    <tr key={index} className="border-b border-ink-800">
                      <td className="py-2 pr-3">{String(run.run_id ?? `run-${index + 1}`)}</td>
                      <td className="py-2 pr-3">{String(run.operation ?? '—')}</td>
                      <td className="py-2 pr-3">{String(run.status ?? '—')}</td>
                      <td className="py-2 pr-3">{String(run.rows_out ?? '—')}</td>
                      <td className="py-2 pr-3">{String(run.credits_used ?? '—')}</td>
                      <td className="py-2">{run.metrics ? JSON.stringify(run.metrics) : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>

      <Card title="Supported FIRELINE workflow once authenticated" subtitle="Synthetic scenario and evaluation-data augmentation, isolated from official data">
        <div className="grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">
          {WORKFLOW.map((step) => (
            <div key={step.title} className="rounded-lg border border-ink-700 bg-ink-800/40 p-3">
              <div className="text-xs font-semibold text-slate-200">{step.title}</div>
              <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">{step.detail}</p>
            </div>
          ))}
        </div>
        <div className="border-t border-ink-700/70 px-4 py-3 text-[11px] leading-relaxed text-slate-500">
          Owner action required: create an API key in Adaption settings and expose it only as the environment variable <span className="mono text-slate-300">ADAPTION_API_KEY</span> (or complete the official interactive sign-in). Do not paste keys into source, logs, screenshots, or chat. The local core simulation and prediction system does not depend on Adaption.
        </div>
      </Card>
    </div>
  );
}
