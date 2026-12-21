import type {
  AdaptionStatus,
  BenchmarkReport,
  BlackoutPayload,
  EvaluationCenterPayload,
  ForecastPayload,
  OverviewPayload,
  ReplayPayload,
  ReportItem,
  ScenariosResponse,
  SensorHealth,
  SimulationConfig,
  SimulationJob,
  SubmissionInfo,
  TerrainPayload,
  TraceStep,
} from './types';

export const API_BASE = (import.meta.env.VITE_API_BASE ?? '').replace(/\/$/, '');

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = 'error') {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit, timeoutMs = 60000): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      ...init,
      signal: init?.signal ?? controller.signal,
      headers: {
        Accept: 'application/json',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...(init?.headers ?? {}),
      },
    });
    const text = await response.text();
    let payload: unknown = null;
    try {
      payload = text ? JSON.parse(text) : null;
    } catch {
      payload = null;
    }
    if (!response.ok) {
      const errorPayload = (payload as { error?: { message?: string; code?: string }; detail?: { message?: string } } | null);
      const message =
        errorPayload?.error?.message ??
        errorPayload?.detail?.message ??
        `Request failed with status ${response.status}`;
      const code = errorPayload?.error?.code ?? 'http_error';
      throw new ApiError(message, response.status, code);
    }
    return payload as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiError('The backend did not answer in time.', 408, 'timeout');
    }
    throw new ApiError(
      'Cannot reach the FIRELINE backend at 127.0.0.1:8000. Start it with the local run script.',
      0,
      'offline',
    );
  } finally {
    window.clearTimeout(timer);
  }
}

export const api = {
  health: () => request<{ status: string; version: string }>('/api/health', undefined, 8000),
  scenarios: () => request<ScenariosResponse>('/api/scenarios'),
  terrain: () => request<TerrainPayload>('/api/terrain'),
  overview: (scenario: string, cutoff: number) =>
    request<OverviewPayload>(`/api/overview/${scenario}/${cutoff}`),
  blackout: (scenario: string, cutoff: number) =>
    request<BlackoutPayload>(`/api/blackout/${scenario}/${cutoff}`),
  forecast: (scenario: string, cutoff: number) =>
    request<ForecastPayload>(`/api/forecast/${scenario}/${cutoff}`, undefined, 90000),
  sensorHealth: (scenario: string, cutoff: number) =>
    request<SensorHealth>(`/api/scenarios/${scenario}/sensor-health/${cutoff}`),
  modelMetadata: () => request<Record<string, unknown>>('/api/models/metadata'),
  datasetReport: (name: string) => request<Record<string, unknown>>(`/api/datasets/${name}`),
  evaluationCenter: () => request<EvaluationCenterPayload>('/api/evaluation/center', undefined, 90000),
  verification: (refresh = false) =>
    request<EvaluationCenterPayload['verification']>(
      `/api/evaluation/verification?refresh=${refresh ? 'true' : 'false'}`,
    ),
  benchmark: (tag = 'nominal') => request<BenchmarkReport>(`/api/strategies/comparison?tag=${tag}`),
  replay: (params: URLSearchParams) =>
    request<ReplayPayload>(`/api/strategies/replay?${params.toString()}`, undefined, 120000),
  adaptionStatus: () => request<AdaptionStatus>('/api/adaption/status'),
  reports: () => request<{ reports: ReportItem[] }>('/api/reports'),
  report: (filename: string) =>
    request<{ filename: string; markdown: string }>(`/api/reports/${encodeURIComponent(filename)}`),
  submission: () => request<SubmissionInfo>('/api/submission'),
  buildPackage: () => request<Record<string, unknown>>('/api/exports/package', { method: 'POST' }, 120000),
  createSimulation: (config: SimulationConfig) =>
    request<SimulationJob>('/api/simulations', { method: 'POST', body: JSON.stringify(config) }),
  simulation: (jobId: string) => request<SimulationJob>(`/api/simulations/${jobId}`),
  simulations: () => request<{ jobs: SimulationJob[] }>('/api/simulations'),
  cancelSimulation: (jobId: string) =>
    request<SimulationJob>(`/api/simulations/${jobId}/cancel`, { method: 'POST' }),
  simulationTrace: (jobId: string) =>
    request<{ job_id: string; steps: TraceStep[] }>(`/api/simulations/${jobId}/trace`, undefined, 60000),
  exportUrls: {
    blind: `${API_BASE}/api/exports/blind.csv`,
    benchmarkJson: (tag: string) => `${API_BASE}/api/exports/benchmark/${tag}.json`,
    benchmarkCsv: (tag: string) => `${API_BASE}/api/exports/benchmark/${tag}.csv`,
    package: `${API_BASE}/api/exports/package`,
  },
};

export function subscribeSimulation(
  jobId: string,
  onUpdate: (job: SimulationJob) => void,
  onDone: (job: SimulationJob) => void,
): () => void {
  const source = new EventSource(`${API_BASE}/api/simulations/${jobId}/events`);
  const handle = (event: MessageEvent<string>) => {
    try {
      const payload = JSON.parse(event.data) as SimulationJob;
      onUpdate(payload);
      if (['completed', 'failed', 'cancelled'].includes(payload.status)) {
        onDone(payload);
        source.close();
      }
    } catch {
      // Ignore malformed keep-alive frames.
    }
  };
  source.addEventListener('progress', handle as EventListener);
  source.addEventListener('done', handle as EventListener);
  source.onerror = () => {
    // Fall back to polling once if the stream drops.
    source.close();
    void api
      .simulation(jobId)
      .then((job) => {
        onUpdate(job);
        if (['completed', 'failed', 'cancelled'].includes(job.status)) onDone(job);
      })
      .catch(() => undefined);
  };
  return () => source.close();
}
