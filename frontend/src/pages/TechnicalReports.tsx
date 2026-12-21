import { useEffect, useState } from 'react';
import { Download, FileText, RefreshCw } from 'lucide-react';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingState, PageHeader } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api } from '../lib/api';
import { fmtBytes } from '../lib/format';
import { Markdown } from '../lib/markdown';
import type { ReportItem } from '../lib/types';

export function TechnicalReports() {
  const reports = useApi(() => api.reports(), []);
  const [active, setActive] = useState<string | null>(null);
  const [content, setContent] = useState<{ filename: string; markdown: string } | null>(null);
  const [loadingContent, setLoadingContent] = useState(false);
  const [contentError, setContentError] = useState<string | null>(null);

  useEffect(() => {
    if (!reports.data?.reports.length || active) return;
    const preferred =
      reports.data.reports.find((item) => item.filename === 'JUDGE_DEMO_GUIDE.md') ??
      reports.data.reports.find((item) => item.filename === 'REQUIREMENTS_TRACEABILITY.md') ??
      reports.data.reports[0];
    setActive(preferred.filename);
  }, [active, reports.data]);

  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    setLoadingContent(true);
    setContentError(null);
    api
      .report(active)
      .then((payload) => {
        if (!cancelled) {
          setContent(payload);
          setLoadingContent(false);
        }
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setContentError(cause instanceof Error ? cause.message : 'Could not load the report.');
          setLoadingContent(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [active]);

  const download = (item: ReportItem) => {
    if (content?.filename === item.filename) {
      const blob = new Blob([content.markdown], { type: 'text/markdown' });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = item.filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } else {
      setActive(item.filename);
    }
  };

  if (reports.loading && !reports.data) return <LoadingState label="Loading technical reports…" />;
  if (reports.error && !reports.data) {
    return <ErrorState message={reports.error} onRetry={reports.reload} offline={reports.offline} />;
  }
  const items = reports.data?.reports ?? [];

  return (
    <div className="space-y-4">
      <PageHeader
        title="Technical Reports"
        description="Methodology, architecture, data quality, simulation assumptions, limitations, evaluation evidence, offline execution, submission guide, and judge walkthrough."
        tag={<Badge tone="cyan">{items.length} local documents</Badge>}
        actions={
          <Button size="sm" onClick={() => reports.reload()}>
            <RefreshCw className="h-3.5 w-3.5" /> Refresh list
          </Button>
        }
      />

      <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
        <Card title="Documents" icon={<FileText className="h-4 w-4" />}>
          <div className="max-h-[70vh] space-y-1 overflow-y-auto p-2">
            {items.map((item) => (
              <button
                key={item.filename}
                type="button"
                onClick={() => setActive(item.filename)}
                aria-current={active === item.filename ? 'page' : undefined}
                className={`flex w-full flex-col gap-0.5 rounded-lg px-3 py-2 text-left transition-colors ${
                  active === item.filename
                    ? 'bg-tactical/10 ring-1 ring-inset ring-tactical/35'
                    : 'hover:bg-ink-800'
                }`}
              >
                <span className={`text-xs font-medium ${active === item.filename ? 'text-tactical-soft' : 'text-slate-300'}`}>
                  {item.title}
                </span>
                <span className="mono text-[10px] text-slate-600">
                  {item.filename} · {fmtBytes(item.bytes)}
                </span>
              </button>
            ))}
            {items.length === 0 && <EmptyState title="No reports found" detail="Documentation files are missing from docs/." />}
          </div>
        </Card>

        <Card
          title={content?.filename === active && items.find((item) => item.filename === active)?.title}
          subtitle={active ?? undefined}
          action={
            active && (
              <Button size="sm" variant="ghost" onClick={() => {
                const item = items.find((entry) => entry.filename === active);
                if (item) download(item);
              }}>
                <Download className="h-3.5 w-3.5" /> Download Markdown
              </Button>
            )
          }
        >
          <div className="max-h-[76vh] overflow-y-auto p-5" data-testid="report-content">
            {loadingContent && <div className="text-xs text-slate-500">Loading report…</div>}
            {contentError && <ErrorState message={contentError} onRetry={() => setActive((value) => value)} />}
            {!loadingContent && !contentError && content && <Markdown source={content.markdown} />}
          </div>
        </Card>
      </div>
    </div>
  );
}
